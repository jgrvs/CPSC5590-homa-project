"""homa_lite receiver: the baseline Receiver plus answers to PING, longer tombstones, a
starvation guard (a share of grants for the oldest message), and a grant window sized from the
measured RTT."""

from homa_baseline import receiver as base
from homa_baseline.receiver import InMessage  # noqa: F401  (re-exported)

from .protocol import (
    Addr,
    DataPacket,
    DonePacket,
    GrantPacket,
    Packet,
    PingPacket,
    UnknownPacket,
)


class Receiver(base.Receiver):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.srpt_granted = 0  # bytes granted by SRPT since the last FIFO grant
        # Statistics: bytes granted by SRPT and by the starvation guard.
        self.srpt_granted_total = 0
        self.fifo_granted_total = 0
        # RTT measurement: smallest grant-to-data time seen per sender, and for each message
        # the grant we are timing: (first byte it allowed, when it was sent).
        self.min_rtt: dict[Addr, float] = {}
        self.rtt_probe: dict[tuple[Addr, int], tuple[int, float]] = {}

    def on_packet(self, src: Addr, pkt: Packet) -> InMessage | None:
        if isinstance(pkt, PingPacket):
            self._on_ping(src, pkt)
            return None
        return super().on_packet(src, pkt)

    def _on_data(self, src: Addr, pkt: DataPacket) -> InMessage | None:
        self._rtt_sample(src, pkt)
        done = super()._on_data(src, pkt)
        if done is not None:
            # The baseline remembers a finished message for receiver_timeout (1 s); keep it
            # long enough that a sender whose DONE was lost still gets DONE for its PINGs.
            self.tombstones[done.key] = self.clock() + self.config.tombstone_lifetime
        return done

    # -- grant window from the measured RTT -----------------------------------------------------

    def _rtt_sample(self, src: Addr, pkt: DataPacket) -> None:
        """Time from a grant to the first byte it allowed: one RTT plus queueing."""
        key = (src, pkt.msg_id)
        probe = self.rtt_probe.get(key)
        if probe is not None and pkt.offset >= probe[0]:
            sample = self.clock() - probe[1]
            # The minimum filters out queueing (and a sender busy with shorter messages);
            # what is left is the path's propagation and transmission time.
            self.min_rtt[src] = min(sample, self.min_rtt.get(src, sample))
            del self.rtt_probe[key]

    def _window(self, slot: int, msg: InMessage) -> int:
        """Bytes this message may have granted but not yet received.

        The baseline allows every message 2 * rtt_bytes, which on a long path caps it at
        2 * rtt_bytes per RTT, well below the link rate. Only the top SRPT message needs to fill
        the link, so only it gets one measured bandwidth-delay product plus rtt_bytes of slack;
        the others keep the baseline's window, so the lower bands cannot fill up with granted
        data. Grants top the window up in steps of about rtt_bytes (see _srpt_grants), so a
        large window never arrives at the switch as one burst.
        """
        cfg = self.config
        base_window = 2 * cfg.rtt_bytes
        if not cfg.adaptive_window or slot > 0 or msg.src not in self.min_rtt:
            return base_window
        bdp = int(cfg.link_mbps * 1e6 / 8 * self.min_rtt[msg.src])
        return max(base_window, bdp + cfg.rtt_bytes)

    def _srpt_grants(self) -> None:
        """The baseline's SRPT scheduler with a per-slot window (see _window).

        Same rule as the baseline (grant once outstanding drops below window - rtt_bytes, then
        top up to the window): with the baseline window of 2 * rtt_bytes this is exactly the
        baseline's "below rtt_bytes, top up to 2 * rtt_bytes".
        """
        candidates = self._candidates()
        cfg = self.config
        now = self.clock()
        unused = max(0, (cfg.max_scheduled_priority + 1) - len(candidates))
        for slot, msg in enumerate(candidates[: cfg.overcommit]):
            msg.priority = max(0, cfg.max_scheduled_priority - slot - unused)
            window = self._window(slot, msg)
            if msg.granted - msg.received < window - cfg.rtt_bytes:
                if msg.key not in self.rtt_probe:
                    self.rtt_probe[msg.key] = (msg.granted, now)
                msg.granted = min(msg.received + window, msg.total_len)
                self.emit(
                    msg.src,
                    GrantPacket(msg.msg_id, msg.granted, msg.priority),
                    cfg.control_priority,
                )
        for key in [k for k in self.rtt_probe if k not in self.active]:
            del self.rtt_probe[key]

    # -- starvation guard ---------------------------------------------------------------------

    def _schedule_grants(self) -> None:
        # Run SRPT and measure how much it granted; once it has granted enough, give the oldest
        # message its share.
        before = sum(m.granted for m in self.active.values())
        self._srpt_grants()
        granted = sum(m.granted for m in self.active.values()) - before
        self.srpt_granted += granted
        self.srpt_granted_total += granted

        f = self.config.fifo_grant_fraction
        if f <= 0:
            return
        threshold = self.config.fifo_grant_increment * (1 - f) / f
        if self.srpt_granted >= threshold and self._fifo_grant():
            self.srpt_granted -= threshold
        # Without a message to give it to, keep at most one FIFO grant owed: a share that went
        # unused while nothing was starving should not turn into a burst later.
        self.srpt_granted = min(self.srpt_granted, threshold)

    def _fifo_grant(self) -> bool:
        """Grant fifo_grant_increment more bytes to the oldest message SRPT is not serving."""
        cfg = self.config
        served = {m.key for m in self._candidates()[: cfg.overcommit]}
        waiting = [m for m in self.active.values() if m.scheduled and m.key not in served]
        if not waiting:
            return False  # SRPT is serving every message that needs grants: nobody starves
        msg = min(waiting, key=lambda m: m.t_first)
        if msg.granted - msg.received + cfg.fifo_grant_increment > 2 * cfg.rtt_bytes:
            # Its earlier FIFO grant has not arrived yet. Keep it within the same 2 * rtt_bytes
            # in-flight limit SRPT grants respect, or the queue at the switch grows.
            return False
        new = min(msg.granted + cfg.fifo_grant_increment, msg.total_len)
        self.fifo_granted_total += new - msg.granted
        msg.granted = new
        # Top scheduled priority: at the bottom levels these bytes would wait in the switch
        # behind the very messages that are starving this one. Remember it, so a RESEND or a
        # keepalive GRANT for this message carries the priority its bytes were granted at.
        msg.priority = cfg.max_scheduled_priority
        self.emit(
            msg.src,
            GrantPacket(msg.msg_id, msg.granted, msg.priority),
            cfg.control_priority,
        )
        return True

    # -- PING ---------------------------------------------------------------------------------

    def _on_ping(self, src: Addr, pkt: PingPacket) -> None:
        """Tell a worried sender where its message stands."""
        key = (src, pkt.msg_id)
        cfg = self.config
        if key in self.tombstones:
            # Finished; our DONE must have been lost.
            self.emit(src, DonePacket(pkt.msg_id), cfg.control_priority)
            return
        msg = self.active.get(key)
        if msg is None:
            # Never seen (every packet lost) or dropped after a long silence.
            self.emit(src, UnknownPacket(pkt.msg_id), cfg.control_priority)
            return
        # In progress. Usually the message is waiting for a grant slot behind shorter messages;
        # if data is missing instead, our own RESEND timer is already handling it. Either way
        # the sender only needs to know we still have the message: repeat the current grant,
        # which changes nothing at the sender except resetting its timeout. The PING also shows
        # the sender is alive, so don't drop the message for silence, but leave the resend timer
        # alone so PINGs cannot postpone loss recovery.
        msg.last_activity = self.clock()
        self.emit(src, GrantPacket(msg.msg_id, msg.granted, msg.priority), cfg.control_priority)

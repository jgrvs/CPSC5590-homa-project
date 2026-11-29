"""homa_lite receiver: the baseline Receiver plus answers to PING, longer tombstones, a
starvation guard (a share of grants for the oldest message), and a grant window sized from the
measured RTT."""

from homa_baseline import receiver as base
from homa_baseline.receiver import InMessage, Key  # noqa: F401  (re-exported)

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
        # used for fast resend: for each message, the first time we saw each gap and the last time
        self.gap_seen: dict[Key, dict[int, float]] = {}  # msg key -> {gap start offset: first seen}
        self.gap_resent: dict[
            Key, dict[int, float]
        ] = {}  # msg key -> {gap start offset: last RESEND}
        self.gap_ends: dict[Key, dict[int, int]] = {}  # msg key -> {gap start offset: gap end}
        self.fast_resends = 0  # stats: RESENDs sent by tier 2
        self.gap_timer_resends = 0  # stats: RESENDs sent by tier 1
        self.duplicate_bytes = 0  # stats: payload bytes received that we already had
        # Incoming bytes: granted (or sent unscheduled) but not yet received, summed over all
        # active messages. Each message is limited on its own, but nothing limits this total,
        # and it is what can pile up in the switch queues during incast. Recorded as the peak,
        # the peak of the part held by demoted messages (granted earlier, then pushed out of
        # SRPT's top `overcommit` by shorter ones), and a time series (time, total, demoted).
        self.peak_incoming = 0
        self.peak_incoming_demoted = 0
        self.incoming_trace: list[tuple[float, int, int]] = []
        self.top_keys: set[Key] = set()  # the messages SRPT chose in its last grant pass

    def on_packet(self, src: Addr, pkt: Packet) -> InMessage | None:
        if isinstance(pkt, PingPacket):
            self._on_ping(src, pkt)
            return None
        return super().on_packet(src, pkt)

    def _on_data(self, src: Addr, pkt: DataPacket) -> InMessage | None:
        self._rtt_sample(src, pkt)
        key = (src, pkt.msg_id)
        before = self.active.get(key)
        received_before = before.received if before is not None else 0
        done = super()._on_data(src, pkt)
        which = done if done is not None else self.active.get(key)
        if before is not None and which is not None:
            new_bytes = which.received - received_before
            self.duplicate_bytes += len(pkt.payload) - new_bytes
        if done is not None:
            # The baseline remembers a finished message for receiver_timeout (1 s); keep it
            # long enough that a sender whose DONE was lost still gets DONE for its PINGs.
            self.tombstones[done.key] = self.clock() + self.config.tombstone_lifetime
            self._forget_gaps(done.key)
            return done
        msg = self.active.get(key)
        if msg is None:
            return None
        now = self.clock()
        self._update_gaps(msg, now)
        self._fast_check(msg, now)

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
        self.top_keys = {m.key for m in candidates[: cfg.overcommit]}
        # When the starvation guard is owed a grant and a message is waiting for one, keep room
        # for it in the budget; otherwise SRPT would use all of it on every pass and the guard
        # would never get a turn.
        guard_waiting = self._guard_owed() and any(
            m.scheduled and m.key not in self.top_keys for m in self.active.values()
        )
        limit = self._incoming_limit(
            candidates, reserve=cfg.fifo_grant_increment if guard_waiting else 0
        )
        incoming = self.incoming_total() if limit is not None else 0
        for slot, msg in enumerate(candidates[: cfg.overcommit]):
            msg.priority = max(0, cfg.max_scheduled_priority - slot - unused)
            window = self._window(slot, msg)
            if msg.granted - msg.received < window - cfg.rtt_bytes:
                target = min(msg.received + window, msg.total_len)
                if limit is not None:
                    # Incoming budget: grant only what still fits. Candidates are in SRPT order,
                    # so once the budget is used up, every message after this one waits too.
                    target = min(target, msg.granted + (limit - incoming))
                    if target <= msg.granted:
                        break
                    incoming += _pending(target, msg.received) - _pending(msg.granted, msg.received)
                if msg.key not in self.rtt_probe:
                    self.rtt_probe[msg.key] = (msg.granted, now)
                msg.granted = target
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
        if f > 0:
            threshold = self._guard_threshold()
            if self.srpt_granted >= threshold and self._fifo_grant():
                self.srpt_granted -= threshold
            # Without a message to give it to, keep at most one FIFO grant owed: a share that
            # went unused while nothing was starving should not turn into a burst later.
            self.srpt_granted = min(self.srpt_granted, threshold)
        self._record_incoming()

    # -- incoming bytes ---------------------------------------------------------------------------

    def incoming_bytes(self) -> tuple[int, int]:
        """(total, demoted): bytes granted or sent unscheduled but not yet received, summed over
        all active messages, and the part of them held by demoted messages.

        A demoted message was granted beyond its unscheduled bytes, still needs grants, and is
        not among the `overcommit` messages SRPT chose in its last grant pass (top_keys, reused
        so this costs no extra sort): shorter messages pushed it out, and the bytes it was
        already granted are still on their way. Messages that are fully granted and finishing,
        and new messages whose unscheduled bytes are arriving, count in the total only.
        """
        total = demoted = 0
        for m in self.active.values():
            pending = _pending(m.granted, m.received)
            total += pending
            if m.key not in self.top_keys and m.scheduled and m.granted > m.unsched_limit:
                demoted += pending
        return total, demoted

    def incoming_total(self) -> int:
        """Bytes granted or sent unscheduled but not yet received, summed over active messages."""
        return sum(_pending(m.granted, m.received) for m in self.active.values())

    # -- incoming budget ------------------------------------------------------------------------

    def _incoming_limit(self, candidates: list[InMessage], reserve: int = 0) -> int | None:
        """The incoming budget for this grant pass, or None when max_incoming is 0 (off).

        `reserve` bytes are held back (for the starvation guard). The result is never below the
        top SRPT message's window plus rtt_bytes: on a long path that window is one
        bandwidth-delay product, and a smaller budget would stop the top message from filling
        the link (the 100 ms RTT problem the RTT-sized window fixed). The extra rtt_bytes leaves
        room for one new message's unscheduled bytes.
        """
        cfg = self.config
        if cfg.max_incoming <= 0:
            return None
        limit = cfg.max_incoming - reserve
        if not candidates:
            return limit
        return max(limit, self._window(0, candidates[0]) + cfg.rtt_bytes)

    # -- incoming bytes (measurement) ---------------------------------------------------------

    def incoming_stats(self) -> dict[str, int]:
        """The peaks, as they go into the run's statistics."""
        return {
            "rx_peak_incoming": self.peak_incoming,
            "rx_peak_incoming_demoted": self.peak_incoming_demoted,
        }

    def _record_incoming(self) -> None:
        total, demoted = self.incoming_bytes()
        self.peak_incoming = max(self.peak_incoming, total)
        self.peak_incoming_demoted = max(self.peak_incoming_demoted, demoted)
        last = self.incoming_trace[-1] if self.incoming_trace else None
        if last is None or (last[1], last[2]) != (total, demoted):
            self.incoming_trace.append((self.clock(), total, demoted))

    def _guard_threshold(self) -> float:
        """SRPT bytes between two guard grants, so the guard gets fifo_grant_fraction of all."""
        f = self.config.fifo_grant_fraction
        return self.config.fifo_grant_increment * (1 - f) / f

    def _guard_owed(self) -> bool:
        f = self.config.fifo_grant_fraction
        return f > 0 and self.srpt_granted >= self._guard_threshold()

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
        limit = self._incoming_limit(self._candidates())
        added = _pending(new, msg.received) - _pending(msg.granted, msg.received)
        if limit is not None and self.incoming_total() + added > limit:
            # The incoming budget is used up; the guard waits like any other grant. Data keeps
            # arriving, so room comes back, and the guard's turn is kept (see _schedule_grants).
            return False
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

    # -- fast resend --------------------------------------------------------------------------

    def _update_gaps(self, msg: InMessage, now: float) -> None:
        if not (self.config.gap_timer or self.config.fast_resend) or not msg.ranges:
            return

        highest = msg.ranges[-1][1]
        current = dict(msg.gaps(highest))

        old_seen = self.gap_seen.get(msg.key, {})
        old_resent = self.gap_resent.get(msg.key, {})
        old_ends = self.gap_ends.get(msg.key, {})

        new_seen, new_resent = {}, {}
        for start, end in current.items():
            if start in old_seen:
                new_seen[start] = old_seen[start]
                if start in old_resent:
                    new_resent[start] = old_resent[start]
            else:
                overlapping = [s for s, e in old_ends.items() if s < end and start < e]
                if overlapping:
                    new_seen[start] = min(old_seen[s] for s in overlapping)
                    times = [old_resent[s] for s in overlapping if s in old_resent]
                    if times:
                        new_resent[start] = max(times)
                else:
                    new_seen[start] = now
        if new_seen:
            self.gap_seen[msg.key] = new_seen
            self.gap_resent[msg.key] = new_resent
            self.gap_ends[msg.key] = current
        else:
            self._forget_gaps(msg.key)

    def _hold(self, src: Addr) -> float:
        """How long a gap must persist before tier 2 may request it"""
        rtt = self.min_rtt.get(src)
        if rtt is None:
            return self.config.resend_interval
        return max(self.config.fast_resend_min_hold, 2 * rtt)

    def _fast_check(self, msg: InMessage, now: float) -> None:
        if not self.config.fast_resend:
            return
        seen = self.gap_seen.get(msg.key)
        if not seen:
            return
        highest = msg.ranges[-1][1]
        threshold = self.config.fast_resend_packets * self.config.max_payload
        hold = self._hold(msg.src)
        for start, end in self.gap_ends[msg.key].items():
            if highest - end < threshold:
                continue
            if now - seen[start] < hold:
                continue
            if self._request_gap(msg, start, end, now):
                self.fast_resends += 1

    def _request_gap(self, msg: InMessage, start: int, end: int, now: float) -> bool:
        resent = self.gap_resent.setdefault(msg.key, {})
        last = resent.get(start)
        if last is not None and now - last < self._gap_interval(msg.src):
            return False
        self.emit(
            msg.src,
            base.ResendPacket(msg.msg_id, start, end - start, msg.priority),
            self.config.control_priority,
        )
        resent[start] = now
        return True

    def _forget_gaps(self, key: Key) -> None:
        self.gap_seen.pop(key, None)
        self.gap_resent.pop(key, None)
        self.gap_ends.pop(key, None)

    def on_timer(self, now: float) -> list[InMessage]:
        baseline_due = {k for k, m in self.active.items() if now >= m.resend_deadline}
        dropped = super().on_timer(now)
        for message in dropped:
            self._forget_gaps(message.key)
        for key in baseline_due:
            if key in self.gap_seen and key in self.active:
                resent = self.gap_resent.setdefault(key, {})
                for start in self.gap_seen[key]:
                    resent[start] = now
        if not self.config.gap_timer:
            return dropped
        for key, seen in list(self.gap_seen.items()):
            if key in baseline_due:
                continue
            msg = self.active.get(key)
            if msg is None:
                self._forget_gaps(key)
                continue
            interval = self._gap_interval(msg.src)  # per sender: messages differ in RTT
            for start, end in self.gap_ends[key].items():
                if now - seen[start] >= interval:
                    if self._request_gap(msg, start, end, now):
                        self.gap_timer_resends += 1
        return dropped

    def next_deadline(self) -> float | None:
        d = super().next_deadline()
        if not self.config.gap_timer:
            return d
        due = []
        for key, seen in self.gap_seen.items():
            interval = self._gap_interval(key[0])  # key is (src, msg_id), so key[0] is the sender
            resent = self.gap_resent.get(key, {})
            for start, first in seen.items():
                t = first + interval
                if start in resent:
                    t = max(t, resent[start] + interval)
                due.append(t)
        if d is not None:
            due.append(d)
        return min(due) if due else None

    def _gap_interval(self, src: Addr) -> float:
        """How long a gap must persist before tier 1 may request it"""
        rtt = self.min_rtt.get(src)
        if rtt is None:
            return self.config.resend_interval
        return max(self.config.resend_interval, self.config.gap_timer_rtt_mult * rtt)


def _pending(granted: int, received: int) -> int:
    """Bytes of a message granted but not yet received. A sender sends whole packets, so a
    message can receive up to one packet more than it was granted: that is nothing still in
    flight, not a negative amount."""
    return max(0, granted - received)

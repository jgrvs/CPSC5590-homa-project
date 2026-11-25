"""homa_lite sender: the baseline Sender plus PING and the reaction to UNKNOWN.

The baseline sender only waits: if the receiver says nothing about a message for sender_timeout,
the message fails. Here the sender asks first. After ping_interval of silence it sends a PING,
and repeats it every ping_interval. Any reply (DONE, UNKNOWN or a keepalive GRANT) resets the
baseline's last_activity, so a message now fails only if the receiver is unreachable.
"""

from homa_baseline import sender as base
from homa_baseline.sender import OutMessage, OutState  # noqa: F401  (re-exported)

from .protocol import Addr, Packet, PingPacket, UnknownPacket


class Sender(base.Sender):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_ping: dict[int, float] = {}  # msg_id -> when we last sent it a PING
        self.unknown_replies = 0  # statistics: UNKNOWN answers acted on

    def on_packet(self, src: Addr, pkt: Packet) -> None:
        # The baseline updates last_activity for any packet about an active message and
        # ignores types it does not know, so UNKNOWN needs only the extra step below.
        super().on_packet(src, pkt)
        if isinstance(pkt, UnknownPacket):
            msg = self.active.get(pkt.msg_id)
            if msg is not None and msg.dest == src:
                self.unknown_replies += 1
                self._resend_unscheduled(msg)

    def _resend_unscheduled(self, msg: OutMessage) -> None:
        """The receiver has no state for this message: send its unscheduled part again.

        Usually every packet was lost, and the unscheduled part is all the receiver needs to
        create the message and grant the rest. But the UNKNOWN can also be stale: the PING
        travels at the top priority and can overtake the message's own unscheduled packets
        still waiting in a lower band. So keep what was sent and granted (an earlier version
        reset both to zero and resent every byte again as grants arrived). If the receiver did
        lose a partly received message, its RESEND timer asks for the rest of what it grants.
        """
        step = self.config.max_payload
        start = 0
        while start < msg.unsched_limit and start < msg.sent:
            self._send_packet(msg, start, self.config.resend_priority)
            start += step

    def on_timer(self, now: float) -> list[OutMessage]:
        failed = super().on_timer(now)  # baseline: fail messages silent for sender_timeout
        for msg_id in list(self.last_ping):
            if msg_id not in self.active:
                del self.last_ping[msg_id]
        for msg in self.active.values():
            if now >= self._ping_due(msg):
                self.last_ping[msg.msg_id] = now
                self.emit(msg.dest, PingPacket(msg.msg_id), self.config.control_priority)
        return failed

    def _ping_due(self, msg: OutMessage) -> float:
        last = max(msg.last_activity, self.last_ping.get(msg.msg_id, 0.0))
        return last + self.config.ping_interval

    def next_deadline(self) -> float | None:
        deadline = super().next_deadline()
        if deadline is None:
            return None
        return min(deadline, min(self._ping_due(m) for m in self.active.values()))

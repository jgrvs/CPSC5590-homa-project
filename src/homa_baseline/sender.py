"""Sender side of Mini-Homa: outgoing-message state and the SRPT send queue.

The Sender is a pure state machine. It never touches sockets or the clock directly; the
Transport feeds it packets and time and gives it an `emit(dest, packet, priority)` callback.
That keeps it testable with a fake clock and a fake, lossy network.
"""

import threading
from collections.abc import Callable
from enum import Enum

from .config import HomaConfig
from .protocol import (
    Addr,
    BusyPacket,
    DataPacket,
    DonePacket,
    GrantPacket,
    Packet,
    ResendPacket,
)

Emit = Callable[[Addr, Packet, int], None]


class OutState(Enum):
    SENDING = "sending"  # some bytes still unsent
    SENT = "sent"  # everything sent, waiting for DONE
    COMPLETED = "completed"
    FAILED = "failed"


class OutMessage:
    """One outgoing message. Created by the application, driven by the Sender."""

    def __init__(self, dest: Addr, data: bytes):
        self.dest = dest
        self.data = data
        self.total_len = len(data)
        self.msg_id = 0
        self.unsched_limit = 0
        self.granted = 0  # sender may transmit packets starting below this offset
        self.sent = 0  # bytes sent in the first pass (always a prefix)
        self.priority = 0
        self.state = OutState.SENDING
        self.error: str | None = None
        self.last_activity = 0.0  # last packet from the receiver
        self.t_start = 0.0
        self.t_finish = 0.0
        self._done = threading.Event()

    @property
    def remaining(self) -> int:
        return self.total_len - self.sent

    @property
    def finished(self) -> bool:
        return self.state in (OutState.COMPLETED, OutState.FAILED)

    def wait(self, timeout: float | None = None) -> bool:
        """Block until the message completes or fails. Returns True only on completion."""
        self._done.wait(timeout)
        return self.state is OutState.COMPLETED

    def _finish(self, state: OutState, now: float, error: str | None = None) -> None:
        self.state = state
        self.error = error
        self.t_finish = now
        self._done.set()


class Sender:
    def __init__(self, config: HomaConfig, emit: Emit, clock: Callable[[], float]):
        self.config = config
        self.emit = emit
        self.clock = clock
        self.next_msg_id = 1
        self.active: dict[int, OutMessage] = {}

    # -- application side -------------------------------------------------------------------

    def submit(self, msg: OutMessage) -> None:
        now = self.clock()
        msg.msg_id = self.next_msg_id
        self.next_msg_id += 1
        msg.unsched_limit = self.config.unscheduled_limit(msg.total_len)
        msg.granted = msg.unsched_limit
        msg.priority = self.config.unscheduled_priority(msg.total_len)
        msg.last_activity = now
        msg.t_start = now
        if msg.total_len == 0:
            # Nothing to send and nothing for the receiver to reassemble.
            msg._finish(OutState.FAILED, now, "empty message")
            return
        self.active[msg.msg_id] = msg

    # -- packets from receivers ---------------------------------------------------------------

    def on_packet(self, src: Addr, pkt: Packet) -> None:
        msg = self.active.get(pkt.msg_id)
        if msg is None or msg.dest != src:
            return  # unknown or stale message; nothing sensible to do
        now = self.clock()
        msg.last_activity = now
        if isinstance(pkt, GrantPacket):
            self._on_grant(msg, pkt)
        elif isinstance(pkt, ResendPacket):
            self._on_resend(msg, pkt)
        elif isinstance(pkt, DonePacket):
            del self.active[msg.msg_id]
            msg._finish(OutState.COMPLETED, now)
        # BUSY is never sent to a sender; anything else is ignored.

    def _on_grant(self, msg: OutMessage, pkt: GrantPacket) -> None:
        if msg.state is not OutState.SENDING:
            return
        if pkt.offset > msg.granted:
            msg.granted = min(pkt.offset, msg.total_len)
            msg.priority = pkt.priority

    def _on_resend(self, msg: OutMessage, pkt: ResendPacket) -> None:
        end = min(pkt.offset + pkt.length, msg.total_len)
        if pkt.offset >= end:
            return
        # A RESEND that reaches past what we were granted means a GRANT was lost: honor it.
        if end > msg.granted and msg.state is OutState.SENDING:
            msg.granted = end
            msg.priority = pkt.priority
        # Retransmit the already-sent packets in the range; whole packets, aligned to the
        # packet grid the first pass used.
        start = pkt.offset - (pkt.offset % self.config.max_payload)
        resent = False
        while start < end and start < msg.sent:
            self._send_packet(msg, start, self.config.resend_priority)
            resent = True
            start += self.config.max_payload
        if not resent:
            # Nothing in the range has gone out yet; tell the receiver we are alive and let
            # the normal send path deliver it.
            self.emit(msg.dest, BusyPacket(msg.msg_id), self.config.control_priority)

    # -- sending ------------------------------------------------------------------------------

    def pump(self) -> None:
        """Send every packet we are currently allowed to, shortest remaining message first."""
        while True:
            msg = self._next_sendable()
            if msg is None:
                return
            self._send_packet(msg, msg.sent, msg.priority)
            msg.sent = min(msg.sent + self.config.max_payload, msg.total_len)
            if msg.sent >= msg.total_len:
                msg.state = OutState.SENT

    def _next_sendable(self) -> OutMessage | None:
        best = None
        for msg in self.active.values():
            if msg.state is OutState.SENDING and msg.sent < msg.granted:
                if best is None or msg.remaining < best.remaining:
                    best = msg
        return best

    def _send_packet(self, msg: OutMessage, offset: int, priority: int) -> None:
        payload = msg.data[offset : offset + self.config.max_payload]
        pkt = DataPacket(msg.msg_id, msg.total_len, offset, msg.unsched_limit, payload)
        self.emit(msg.dest, pkt, priority)

    # -- timers -------------------------------------------------------------------------------

    def on_timer(self, now: float) -> list[OutMessage]:
        """Fail messages whose receiver has been silent too long. Returns the failed ones."""
        failed = []
        for msg in list(self.active.values()):
            if now - msg.last_activity >= self.config.sender_timeout:
                del self.active[msg.msg_id]
                msg._finish(OutState.FAILED, now, "no response from receiver")
                failed.append(msg)
        return failed

    def next_deadline(self) -> float | None:
        if not self.active:
            return None
        return min(m.last_activity for m in self.active.values()) + self.config.sender_timeout

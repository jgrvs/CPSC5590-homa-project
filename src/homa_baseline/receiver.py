"""Receiver side of Mini-Homa: reassembly, the SRPT grant scheduler, and loss recovery.

Like the Sender, this is a pure state machine driven by the Transport.

Scheduling follows the reference implementation: each sender's shortest-remaining incomplete
message is that sender's candidate; candidates are ranked by remaining bytes; the top
`overcommit` candidates get grants, with priorities assigned by rank. A grant is issued when a
message's outstanding window (granted but not yet received) falls below `rtt_bytes`, and it
tops the window up to `2 * rtt_bytes`.

Loss recovery is receiver-driven. Each message has a resend timer that is reset by new data.
When it expires, the receiver sends a RESEND for every missing range below what it has
granted. The sender retransmits the ranges it already sent; for ranges it has not sent (because
a GRANT was lost, or it is busy with shorter messages) the RESEND doubles as a grant.
"""

from collections.abc import Callable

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
Key = tuple[Addr, int]


class InMessage:
    def __init__(self, src: Addr, msg_id: int, total_len: int, unsched_limit: int, now: float):
        self.src = src
        self.msg_id = msg_id
        self.total_len = total_len
        self.unsched_limit = unsched_limit
        self.buf = bytearray(total_len)
        self.ranges: list[tuple[int, int]] = []  # received [start, end) ranges, sorted, merged
        self.received = 0
        self.granted = unsched_limit
        self.priority = 0
        self.last_activity = now  # last DATA or BUSY from the sender
        self.resend_deadline = now  # set properly by _touch()
        self.t_first = now

    @property
    def key(self) -> Key:
        return (self.src, self.msg_id)

    @property
    def remaining(self) -> int:
        return self.total_len - self.received

    @property
    def complete(self) -> bool:
        return self.received >= self.total_len

    @property
    def scheduled(self) -> bool:
        """True while the message still needs grants."""
        return self.total_len > self.unsched_limit and self.granted < self.total_len

    @property
    def data(self) -> bytes:
        return bytes(self.buf)

    def add(self, offset: int, payload: bytes) -> int:
        """Store a segment. Returns the number of new bytes."""
        start, end = offset, offset + len(payload)
        if start >= end:
            return 0
        self.buf[start:end] = payload
        # Merge [start, end) into the sorted, disjoint range list. Existing ranges never
        # overlap each other, so subtracting each one's overlap with the new segment counts
        # every previously-seen byte exactly once.
        new_bytes = end - start
        lo, hi = start, end
        merged = []
        for s, e in self.ranges:
            if e < start or s > end:
                merged.append((s, e))
            else:
                new_bytes -= max(0, min(e, end) - max(s, start))
                lo, hi = min(s, lo), max(e, hi)
        merged.append((lo, hi))
        merged.sort()
        self.ranges = merged
        self.received += new_bytes
        return new_bytes

    def gaps(self, limit: int) -> list[tuple[int, int]]:
        """Missing [start, end) ranges below `limit`."""
        gaps = []
        pos = 0
        for s, e in self.ranges:
            if s >= limit:
                break
            if s > pos:
                gaps.append((pos, s))
            pos = max(pos, e)
        if pos < limit:
            gaps.append((pos, limit))
        return gaps


class Receiver:
    def __init__(self, config: HomaConfig, emit: Emit, clock: Callable[[], float]):
        self.config = config
        self.emit = emit
        self.clock = clock
        self.active: dict[Key, InMessage] = {}
        # Recently completed messages, so a late duplicate gets a DONE instead of new state.
        self.tombstones: dict[Key, float] = {}

    # -- packets from senders -----------------------------------------------------------------

    def on_packet(self, src: Addr, pkt: Packet) -> InMessage | None:
        """Process a packet. Returns the message if this packet completed it."""
        if isinstance(pkt, DataPacket):
            return self._on_data(src, pkt)
        if isinstance(pkt, BusyPacket):
            msg = self.active.get((src, pkt.msg_id))
            if msg is not None:
                self._touch(msg, self.clock())
        return None

    def _on_data(self, src: Addr, pkt: DataPacket) -> InMessage | None:
        now = self.clock()
        key = (src, pkt.msg_id)
        if key in self.tombstones:
            self.emit(src, DonePacket(pkt.msg_id), self.config.control_priority)
            return None
        msg = self.active.get(key)
        if msg is None:
            if pkt.total_len == 0 or pkt.unsched_limit > pkt.total_len:
                return None
            msg = InMessage(src, pkt.msg_id, pkt.total_len, pkt.unsched_limit, now)
            msg.priority = self.config.unscheduled_priority(pkt.total_len)
            self.active[key] = msg
        elif pkt.total_len != msg.total_len:
            return None  # inconsistent with what we already know; ignore
        if pkt.offset + len(pkt.payload) > msg.total_len:
            return None
        msg.add(pkt.offset, pkt.payload)
        self._touch(msg, now)
        if msg.complete:
            del self.active[key]
            self.tombstones[key] = now + self.config.receiver_timeout
            self.emit(src, DonePacket(msg.msg_id), self.config.control_priority)
            self._schedule_grants()
            return msg
        self._schedule_grants()
        return None

    def _touch(self, msg: InMessage, now: float) -> None:
        msg.last_activity = now
        msg.resend_deadline = now + self.config.resend_interval

    # -- grant scheduler ----------------------------------------------------------------------

    def _candidates(self) -> list[InMessage]:
        best: dict[Addr, InMessage] = {}
        for msg in self.active.values():
            if not msg.scheduled:
                continue
            cur = best.get(msg.src)
            if cur is None or msg.remaining < cur.remaining:
                best[msg.src] = msg
        return sorted(best.values(), key=lambda m: m.remaining)

    def _schedule_grants(self) -> None:
        candidates = self._candidates()
        cfg = self.config
        # With fewer candidates than scheduled levels, use the lowest levels so that a new,
        # shorter message can be slotted above the current ones without regranting them.
        unused = max(0, (cfg.max_scheduled_priority + 1) - len(candidates))
        for slot, msg in enumerate(candidates[: cfg.overcommit]):
            msg.priority = max(0, cfg.max_scheduled_priority - slot - unused)
            if msg.granted - msg.received < cfg.rtt_bytes:
                msg.granted = min(msg.received + 2 * cfg.rtt_bytes, msg.total_len)
                self.emit(
                    msg.src,
                    GrantPacket(msg.msg_id, msg.granted, msg.priority),
                    cfg.control_priority,
                )

    # -- timers -------------------------------------------------------------------------------

    def on_timer(self, now: float) -> list[InMessage]:
        """Run resend timers and drop stale messages. Returns the dropped messages."""
        dropped = []
        for key, expiry in list(self.tombstones.items()):
            if now >= expiry:
                del self.tombstones[key]
        for key, msg in list(self.active.items()):
            if now < msg.resend_deadline:
                continue
            msg.resend_deadline = now + self.config.resend_interval
            limit = min(msg.granted, msg.total_len)
            if msg.received >= limit:
                # Everything we granted has arrived. The sender is waiting on us (it is not in
                # a grant slot right now), so its silence means nothing: don't count it.
                msg.last_activity = now
                continue
            if now - msg.last_activity >= self.config.receiver_timeout:
                del self.active[key]
                dropped.append(msg)
                continue
            for start, end in msg.gaps(limit):
                self.emit(
                    msg.src,
                    ResendPacket(msg.msg_id, start, end - start, msg.priority),
                    self.config.control_priority,
                )
        if dropped:
            self._schedule_grants()
        return dropped

    def next_deadline(self) -> float | None:
        deadlines = [m.resend_deadline for m in self.active.values()]
        deadlines.extend(self.tombstones.values())
        return min(deadlines) if deadlines else None

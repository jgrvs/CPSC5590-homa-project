"""Test doubles: a controllable clock and an in-memory network joining Senders and Receivers.

Packets are queued at emit time and delivered only when the test says so, which makes loss,
reordering and timing deterministic.
"""

from collections import deque

from homa_baseline.protocol import Addr, Packet


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeNet:
    """Routes emitted packets between endpoints registered by address."""

    def __init__(self):
        self.endpoints: dict[Addr, object] = {}
        self.queue: deque[tuple[Addr, Addr, Packet, int]] = deque()
        self.log: list[tuple[Addr, Addr, Packet, int]] = []
        self.drop = lambda src, dest, pkt: False  # override to inject loss

    def attach(self, addr: Addr, endpoint) -> None:
        """Endpoint is anything with on_packet(src, pkt)."""
        self.endpoints[addr] = endpoint

    def emitter(self, src: Addr):
        def emit(dest: Addr, pkt: Packet, priority: int) -> None:
            self.log.append((src, dest, pkt, priority))
            if not self.drop(src, dest, pkt):
                self.queue.append((src, dest, pkt, priority))

        return emit

    def deliver(self) -> list[tuple[Addr, Packet, object]]:
        """Deliver everything queued (including packets generated while delivering).

        Returns what each endpoint's on_packet returned, for callers that care about
        completed messages.
        """
        results = []
        while self.queue:
            src, dest, pkt, _ = self.queue.popleft()
            endpoint = self.endpoints[dest]
            results.append((src, pkt, endpoint.on_packet(src, pkt)))
        return results

    def sent(self, ptype) -> list[Packet]:
        return [pkt for _, _, pkt, _ in self.log if isinstance(pkt, ptype)]

    def clear_log(self) -> None:
        self.log.clear()

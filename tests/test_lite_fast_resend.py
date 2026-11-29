"""homa_lite fast resend: tier 1 (per-gap timer) and tier 2 (data past the gap + hold)."""

from fakes import FakeClock
from homa_lite.config import HomaConfig
from homa_lite.protocol import DataPacket, ResendPacket
from homa_lite.receiver import Receiver

SRC = ("10.0.0.1", 5000)
KEY = (SRC, 1)
P = HomaConfig().max_payload
TOTAL = 200 * P
INTERVAL = HomaConfig().resend_interval

BOTH_OFF = HomaConfig(gap_timer=False, fast_resend=False)
TIER1 = HomaConfig(gap_timer=True, fast_resend=False)
TIER2 = HomaConfig(gap_timer=False, fast_resend=True)


class Harness:
    def __init__(self, cfg: HomaConfig, rtt: float | None = None):
        self.clock = FakeClock()
        self.sent: list[tuple[float, object]] = []
        self.rx = Receiver(
            cfg, lambda dest, pkt, prio: self.sent.append((self.clock(), pkt)), self.clock
        )
        if rtt is not None:
            self.rx.min_rtt[SRC] = rtt  # as if the grant-window code had measured it

    def feed(self, indices, spacing: float = 0.005) -> None:
        for i in indices:
            self.rx.on_packet(SRC, DataPacket(1, TOTAL, i * P, TOTAL, bytes(P)))
            self.clock.advance(spacing)
            self.rx.on_timer(self.clock())

    def resends(self, offset: int) -> list[float]:
        return [t for t, p in self.sent if isinstance(p, ResendPacket) and p.offset == offset]


def test_gap_stalls_without_fix():
    # The bug: packet 1 lost, data keeps arriving for ~400 ms, the hole is never requested.
    h = Harness(BOTH_OFF)
    h.feed([0] + list(range(2, 82)))
    assert h.resends(P) == []


def test_tier1_requests_hole_while_data_flows():
    h = Harness(TIER1)
    h.feed([0])
    gap_opened = h.clock()
    h.feed(range(2, 82))
    times = h.resends(P)
    assert times and INTERVAL <= times[0] - gap_opened <= INTERVAL + 0.005 + 1e-9


def test_resends_are_rate_limited():
    # The storm guard: one RESEND per hole per resend_interval, whichever tier asks.
    h = Harness(TIER1)
    h.feed([0] + list(range(2, 160)))
    times = h.resends(P)
    assert len(times) >= 2
    assert all(b - a >= INTERVAL - 1e-9 for a, b in zip(times, times[1:], strict=False))


def test_no_double_request_when_baseline_timer_fires():
    h = Harness(TIER1)
    h.feed([0, 2])
    h.clock.advance(INTERVAL + 0.01)
    h.rx.on_timer(h.clock())
    assert len(h.resends(P)) == 1


def test_tier2_fires_after_three_packets_and_hold():
    # hold = max(10 ms, 2 * 2 ms) = 10 ms; packet 4 is 3 packets past the hole, 12 ms after it
    # opened. (6 ms spacing: exactly 10 ms can round a hair under the hold on the fake clock.)
    h = Harness(TIER2, rtt=0.002)
    h.feed([0, 2, 3], spacing=0.006)
    assert h.resends(P) == []
    h.feed([4], spacing=0.006)
    assert len(h.resends(P)) == 1


def test_tier2_waits_out_reordering():
    # Plenty of data past the hole, but younger than the hold (2 * 50 ms): no RESEND yet.
    h = Harness(TIER2, rtt=0.050)
    h.feed([0] + list(range(2, 12)), spacing=0.001)
    assert h.resends(P) == []


def test_shrunk_gap_is_not_rerequested():
    # After a RESEND for [1400, 5600), the first retransmitted packet arrives; the rest of the
    # hole has a new start but must inherit the RESEND time, not be asked for again.
    h = Harness(TIER2, rtt=0.002)
    h.feed([0, 4, 5, 6, 7])
    assert len(h.resends(P)) == 1
    h.feed([1] + list(range(8, 20)))
    assert h.resends(2 * P) == []


def test_gap_state_cleared_on_complete():
    h = Harness(TIER1)
    h.feed([0, 2, 3])
    h.feed([1] + list(range(4, 200)), spacing=0.0001)
    assert KEY not in h.rx.active
    assert h.rx.gap_seen == {} and h.rx.gap_resent == {} and h.rx.gap_ends == {}


def test_counters_exported_to_transport_stats():
    import collections

    from homa_lite.transport import Transport

    h = Harness(TIER1)
    h.feed([0, 1, 1] + list(range(3, 4)))  # one duplicate packet
    h.rx.gap_timer_resends, h.rx.fast_resends = 2, 3  # pretend values
    t = Transport.__new__(Transport)  # skip __init__ (it would open a socket)
    t.receiver, t.stats = h.rx, collections.Counter()
    t._export_fast_resend_stats()
    assert t.stats["rx_gap_timer_resends"] == 2
    assert t.stats["rx_fast_resends"] == 3
    assert t.stats["rx_duplicate_bytes"] == P


def test_tier1_waits_longer_on_a_long_rtt():
    # Measured RTT 100 ms -> interval = max(200 ms, 4 * 100 ms) = 400 ms.
    h = Harness(TIER1, rtt=0.100)
    h.feed([0])
    gap_opened = h.clock()
    h.feed(range(2, 80))  # 78 * 5 ms = 390 ms
    assert h.resends(P) == []
    h.feed(range(80, 84))
    times = h.resends(P)
    assert len(times) == 1 and times[0] - gap_opened >= 0.400 - 1e-9


def test_tier1_unchanged_on_a_short_rtt():
    # Measured RTT 4 ms -> 4 * 4 ms < 200 ms, so the floor applies: same as before.
    h = Harness(TIER1, rtt=0.004)
    h.feed([0])
    gap_opened = h.clock()
    h.feed(range(2, 82))
    times = h.resends(P)
    assert times and INTERVAL <= times[0] - gap_opened <= INTERVAL + 0.005 + 1e-9

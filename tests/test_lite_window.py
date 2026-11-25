"""homa_lite grant window: the top SRPT message gets one measured bandwidth-delay product.

The fake network delivers instantly, so a long path is modeled by advancing the clock between
rounds: each World.step() is one round trip (senders send what they are allowed, the receiver
answers), and advancing the clock by `rtt` before the next step makes every grant-to-data time
equal to `rtt`.
"""

import pytest
from test_lite_sender_receiver import S1, S2, World, payload

from homa_lite.config import HomaConfig

CFG = HomaConfig()  # link_mbps = 10
RTT = 0.100
BDP = int(CFG.link_mbps * 1e6 / 8 * RTT)  # 125,000 bytes


def run_rounds(w: World, rounds: int, rtt: float = RTT) -> None:
    for _ in range(rounds):
        w.step()
        w.clock.advance(rtt)


def outstanding(w: World, src, msg) -> int:
    m = w.receiver.active[(src, msg.msg_id)]
    return m.granted - m.received


def test_rtt_is_measured_from_grant_to_data():
    w = World(CFG)
    w.send(S1, payload(1_000_000))
    run_rounds(w, 3)
    assert w.receiver.min_rtt[S1] == pytest.approx(RTT)


def test_top_message_window_grows_to_the_bdp():
    w = World(CFG)
    big = w.send(S1, payload(2_000_000))
    run_rounds(w, 4)
    # Baseline would keep at most 2 * rtt_bytes = 20 KB outstanding.
    assert outstanding(w, S1, big) > 2 * CFG.rtt_bytes
    assert outstanding(w, S1, big) <= 2 * BDP


def test_window_gives_more_bytes_per_round_trip():
    # Same number of round trips: with the adaptive window far more of the message arrives.
    def received_after(cfg):
        w = World(cfg)
        msg = w.send(S1, payload(2_000_000))
        run_rounds(w, 8)
        return w.receiver.active[(S1, msg.msg_id)].received

    fixed = received_after(HomaConfig(adaptive_window=False))
    adaptive = received_after(CFG)
    assert fixed <= 8 * 2 * CFG.rtt_bytes + CFG.rtt_bytes + CFG.max_payload
    assert adaptive > 3 * fixed


def test_only_the_top_message_gets_the_large_window():
    w = World(CFG)
    short = w.send(S1, payload(800_000, seed=1))
    long = w.send(S2, payload(2_000_000, seed=2))
    for _ in range(6):
        w.step()
        w.clock.advance(RTT)
        assert outstanding(w, S2, long) <= 2 * CFG.rtt_bytes  # second in SRPT order
    assert outstanding(w, S1, short) > 2 * CFG.rtt_bytes  # first in SRPT order


def test_adaptive_window_off_is_the_baseline_window():
    w = World(HomaConfig(adaptive_window=False))
    big = w.send(S1, payload(2_000_000))
    for _ in range(6):
        w.step()
        w.clock.advance(RTT)
        assert outstanding(w, S1, big) <= 2 * CFG.rtt_bytes


def test_minimum_filters_out_queueing_delay():
    w = World(CFG)
    w.send(S1, payload(3_000_000))
    run_rounds(w, 3, rtt=RTT)
    run_rounds(w, 3, rtt=RTT * 5)  # data now waits in a queue: samples are larger
    assert w.receiver.min_rtt[S1] == pytest.approx(RTT)


def test_short_path_keeps_the_baseline_window():
    # 4 ms RTT: the BDP (5 KB) is below rtt_bytes, so nothing changes from the baseline.
    w = World(CFG)
    big = w.send(S1, payload(1_000_000))
    for _ in range(6):
        w.step()
        w.clock.advance(0.004)
        assert outstanding(w, S1, big) <= 2 * CFG.rtt_bytes

"""analyze.py's latency summary, in particular lost messages counted as timeouts."""

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))

from analyze import fmt, percentile, percentile_with_lost, summarize  # noqa: E402


def test_no_lost_messages_matches_plain_percentile():
    values = [float(v) for v in range(1, 101)]
    for p in (0.5, 0.9, 0.99):
        assert percentile_with_lost(values, 0, p) == pytest.approx(percentile(values, p))


def test_lost_messages_push_p99_to_infinity():
    # 98 delivered + 2 lost: the 99th percentile falls between the slowest delivered message
    # and a lost one, so it is a timeout.
    delivered = [float(v) for v in range(98)]
    assert math.isinf(percentile_with_lost(delivered, 2, 0.99))
    assert percentile_with_lost(delivered, 2, 0.5) == pytest.approx(49.5)


def test_one_lost_in_a_thousand_does_not_change_p99_much():
    delivered = [float(v) for v in range(999)]
    p99 = percentile_with_lost(delivered, 1, 0.99)
    assert not math.isinf(p99)
    assert p99 == pytest.approx(percentile(delivered + [999.0], 0.99))


def test_everything_lost():
    assert math.isinf(percentile_with_lost([], 5, 0.5))
    assert math.isnan(percentile_with_lost([], 0, 0.5))


def test_fmt_shows_lost_and_missing():
    assert fmt(math.inf) == "lost"
    assert fmt(math.nan) == "-"
    assert fmt(12.345) == "12.3"


def test_summarize_counts_lost_per_bin():
    sent = [{"size": 500, "status": "completed"} for _ in range(99)]
    sent.append({"size": 500, "status": "failed"})
    received = [
        {"size": 500, "latency_ms": float(i), "t_send_ns": 0, "t_recv_ns": 10**9} for i in range(99)
    ]
    run = {"label": "x", "meta": {}, "received": received, "sent": sent}
    small = summarize(run)["bins"][0]
    assert small["sent"] == 100 and small["delivered"] == 99 and small["lost"] == 1
    # Over delivered messages only, the P99 looks normal; counting the lost one it does not.
    assert not math.isinf(small["p99_ms"])
    assert math.isinf(small["p99_all_ms"])

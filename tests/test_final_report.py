"""final_report.py: combining seeds, formatting, and reading a results tree."""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))

from final_report import collect, fmt_cell, fmt_value, median_range, tables  # noqa: E402


def test_median_range_ignores_nan_and_keeps_lost_last():
    assert median_range([3.0, math.nan, 1.0, 2.0]) == (2.0, 1.0, 3.0)
    med, lo, hi = median_range([5.0, math.inf, math.inf])
    assert math.isinf(med) and lo == 5.0 and math.isinf(hi)
    assert all(math.isnan(x) for x in median_range([math.nan]))


def test_fmt_value_units():
    assert fmt_value(3.25, "ms") == "3.2 ms"
    assert fmt_value(142.0, "ms") == "142 ms"
    assert fmt_value(6600.0, "ms") == "6.6 s"
    assert fmt_value(math.inf, "ms") == "lost"
    assert fmt_value(99.15, "%") == "99.2%"
    assert fmt_value(math.nan, "n") == "-"


def test_fmt_cell_shows_range_only_when_seeds_differ():
    assert fmt_cell([10.0, 10.0, 10.0], "ms") == "10 ms"
    assert fmt_cell([12.0, 10.0, 30.0], "ms") == "12 ms (10 ms–30 ms)"
    assert fmt_cell([12.0, 10.0, math.inf], "ms") == "12 ms (10 ms–lost)"


def write_run(path: Path, latencies: list[float], lost: int, commit: str = "abc1234") -> None:
    path.mkdir(parents=True)
    meta = {"args": {"transport": "homa_lite"}, "offered_load_mbit": 7.0, "commit": commit}
    (path / "meta.json").write_text(json.dumps(meta))
    with open(path / "receiver.jsonl", "w") as f:
        for i, lat in enumerate(latencies):
            rec = {"sender": 0, "seq": i, "size": 500, "latency_ms": lat}
            f.write(json.dumps({**rec, "t_send_ns": 0, "t_recv_ns": 10**9}) + "\n")
    with open(path / "sender_0.jsonl", "w") as f:
        for i in range(len(latencies) + lost):
            f.write(json.dumps({"seq": i, "size": 500, "status": "completed"}) + "\n")
    (path / "qdisc_stats.json").write_text(json.dumps({"bands": {"0": {"dropped": 7}}}))
    (path / "summary.json").write_text("{}")  # marks the run as finished


def test_collect_and_tables(tmp_path):
    for seed, lost in ((1, 0), (2, 0), (3, 2)):
        write_run(tmp_path / "loss1" / "homa_lite" / f"seed{seed}", [1.0] * 98, lost)
    (tmp_path / "loss1" / "homa_lite" / "seed4").mkdir()  # a run still in progress
    rows = collect(tmp_path)
    assert len(rows) == 3
    assert {r["seed"] for r in rows} == {"1", "2", "3"}
    assert [r["drops"] for r in rows] == [7, 7, 7]
    lost_run = next(r for r in rows if r["seed"] == "3")
    assert math.isinf(lost_run["small_p99"]) and lost_run["delivered_pct"] == 98.0
    text = tables(rows)
    assert "### 1% loss (seeds 1, 2, 3)" in text
    # Median small P99 is 1 ms; one seed lost messages, which shows in the range.
    assert "| homa_lite | 100.0% (98.0%–100.0%) | 1.0 ms | 1.0 ms (1.0 ms–lost) |" in text

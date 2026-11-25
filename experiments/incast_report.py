"""Summarize incast runs: how long each synchronized burst takes, and what it does to the rest.

    python3 experiments/incast_report.py results/incast/n4_tcp results/incast/n4_homa_lite ...

For each results directory (made with run_experiment.py --incast-every/--incast-size) it
prints, per transport:

- burst completion time: for each incast event, from the moment all senders fire to the last
  of their messages arriving (median and worst over all events), and how many burst messages
  were delivered;
- the latency of the ordinary small messages (<= 1400 B, not part of a burst), P50 and P99;
- packets dropped at the bottleneck switch.

Burst messages are the ones whose size equals the incast size and that were submitted within
a few milliseconds of each other by all senders.
"""

import argparse
import json
from pathlib import Path


def percentile(values: list[float], q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else float("nan")


def load(d: Path) -> dict:
    meta = json.loads((d / "meta.json").read_text())
    rx = [json.loads(line) for line in (d / "receiver.jsonl").open()]
    sent = []
    for f in sorted(d.glob("sender_*.jsonl")):
        index = int(f.stem.split("_")[1])
        sent += [dict(json.loads(line), sender=index) for line in f.open()]
    qdisc = json.loads((d / "qdisc_stats.json").read_text())
    return {"meta": meta, "rx": rx, "sent": sent, "qdisc": qdisc}


def bursts(run: dict) -> list[list[dict]]:
    """Group the incast messages into events by their send time."""
    size = run["meta"]["workload"]["incast_size"]
    every = run["meta"]["workload"]["incast_every"]
    msgs = sorted((m for m in run["sent"] if m["size"] == size), key=lambda m: m["t_send_ns"])
    groups: list[list[dict]] = []
    for m in msgs:
        if groups and m["t_send_ns"] - groups[-1][0]["t_send_ns"] < every * 0.5e9:
            groups[-1].append(m)
        else:
            groups.append([m])
    senders = run["meta"]["args"]["senders"]
    return [g for g in groups if len(g) == senders]  # drops any ordinary message of that size


def summarize(d: Path) -> dict:
    run = load(d)
    recv = {(r["sender"], r["seq"]): r for r in run["rx"]}
    times, delivered, total = [], 0, 0
    burst_keys = set()
    for g in bursts(run):
        start = min(m["t_send_ns"] for m in g)
        arrivals = [
            recv[(m["sender"], m["seq"])]["t_recv_ns"] for m in g if (m["sender"], m["seq"]) in recv
        ]
        burst_keys |= {(m["sender"], m["seq"]) for m in g}
        total += len(g)
        delivered += len(arrivals)
        if len(arrivals) == len(g):
            times.append((max(arrivals) - start) / 1e6)
    small = [r["latency_ms"] for k, r in recv.items() if r["size"] <= 1400 and k not in burst_keys]
    q = run["qdisc"]
    if q.get("bands"):  # priority port: the per-band (netem leaf) counters
        drops = sum(b["dropped"] for b in q["bands"].values())
    else:  # plain port; runs made before the qdisc_drops fix counted each drop twice here
        drops = q.get("bottleneck_drops")
    return {
        "transport": run["meta"]["args"]["transport"],
        "senders": run["meta"]["args"]["senders"],
        "bursts": len(times),
        "burst_delivered": f"{delivered}/{total}",
        "burst_p50_ms": percentile(times, 0.5),
        "burst_max_ms": max(times) if times else float("nan"),
        "small_p50_ms": percentile(small, 0.5),
        "small_p99_ms": percentile(small, 0.99),
        "switch_drops": drops,
        "delivered": f"{len(run['rx'])}/{len(run['sent'])}",
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("dirs", nargs="+", type=Path)
    a = p.parse_args()
    cols = [
        "transport",
        "senders",
        "burst_delivered",
        "burst_p50_ms",
        "burst_max_ms",
        "small_p50_ms",
        "small_p99_ms",
        "switch_drops",
        "delivered",
    ]
    print("  ".join(f"{c:>15}" for c in cols))
    for d in a.dirs:
        s = summarize(d)
        row = [f"{s[c]:15.1f}" if isinstance(s[c], float) else f"{s[c]!s:>15}" for c in cols]
        print("  ".join(row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

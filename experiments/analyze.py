#!/usr/bin/env python3
"""Summarize one or more experiment result directories.

    python3 experiments/analyze.py results/homa results/tcp [--plot results/compare.png]

Prints, per run and message-size bin: messages sent, fraction delivered, P50/P99/max one-way
latency, and for large messages the median goodput. Writes summary.json into each directory.

P50/P99/max are over delivered messages only, so a message that never arrives does not count
against them. "P99 all" counts every sent message and treats one that never arrived as a timeout
(infinitely late), so a transport cannot look faster by losing its slowest messages; it reads
"lost" when the percentile falls on such a message.
"""

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

BINS = [
    ("<=1.4 KB", 0, 1_400),
    ("1.4-15 KB", 1_400, 15_000),
    ("15-100 KB", 15_000, 100_000),
    (">100 KB", 100_000, math.inf),
]

# Categorical palette, fixed order (see docs: never cycled or re-ordered per run).
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"]


def percentile(values: list[float], p: float) -> float:
    if not values:
        return math.nan
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (k - lo)


def percentile_with_lost(values: list[float], lost: int, p: float) -> float:
    """Percentile over delivered latencies plus `lost` messages that never arrived (infinite).

    Same interpolation as percentile(). If the percentile falls on or past a lost message the
    result is math.inf: the message took longer than the whole run.
    """
    n = len(values) + lost
    if n == 0:
        return math.nan
    s = sorted(values) + [math.inf] * lost
    k = (n - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi or math.isinf(s[hi]):
        return s[lo] if lo == hi else math.inf
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def load_run(path: Path) -> dict:
    meta = json.loads((path / "meta.json").read_text()) if (path / "meta.json").exists() else {}
    args = meta.get("args", {})
    label = args.get("transport", path.name)
    if label == "tcp":
        label += f" ({args.get('tcp_mode', 'stream')})"
    elif args.get("no_priority"):
        label += " (no priority)"
    if args.get("loss"):
        label += f", loss {args['loss']:g}%"
    if args.get("homa_config"):
        label += f", {args['homa_config']}"
    received = read_jsonl(path / "receiver.jsonl")
    sent = []
    for f in sorted(path.glob("sender_*.jsonl")):
        sent.extend(read_jsonl(f))
    return {"path": path, "label": label, "meta": meta, "received": received, "sent": sent}


def summarize(run: dict) -> dict:
    received, sent = run["received"], run["sent"]
    bins = []
    for name, lo, hi in BINS:
        lat = [r["latency_ms"] for r in received if lo < r["size"] <= hi]
        n_sent = sum(1 for s in sent if lo < s["size"] <= hi)
        row = {
            "bin": name,
            "sent": n_sent,
            "delivered": len(lat),
            "delivered_frac": len(lat) / n_sent if n_sent else math.nan,
            "p50_ms": percentile(lat, 0.50),
            "p99_ms": percentile(lat, 0.99),
            "max_ms": max(lat) if lat else math.nan,
            "lost": max(0, n_sent - len(lat)),
            "p99_all_ms": percentile_with_lost(lat, max(0, n_sent - len(lat)), 0.99),
        }
        if lo >= 100_000 and lat:
            goodput = [
                r["size"] * 8 / (r["latency_ms"] / 1e3) / 1e6 for r in received if r["size"] > lo
            ]
            row["goodput_mbit_p50"] = statistics.median(goodput)
        bins.append(row)
    total_bytes = sum(r["size"] for r in received)
    if received:
        span = (max(r["t_recv_ns"] for r in received) - min(r["t_send_ns"] for r in received)) / 1e9
    else:
        span = math.nan
    failed = sum(1 for s in sent if s.get("status") == "failed")
    return {
        "label": run["label"],
        "messages_sent": len(sent),
        "messages_delivered": len(received),
        "sender_reported_failures": failed,
        "throughput_mbit": total_bytes * 8 / span / 1e6 if span else math.nan,
        "offered_load_mbit": run["meta"].get("offered_load_mbit"),
        "bins": bins,
    }


def fmt(x: float, nd: int = 1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    return "lost" if math.isinf(x) else f"{x:.{nd}f}"


def print_summary(s: dict) -> None:
    print(f"\n== {s['label']} ==")
    print(
        f"sent {s['messages_sent']}, delivered {s['messages_delivered']}, "
        f"sender-reported failures {s['sender_reported_failures']}, "
        f"throughput {fmt(s['throughput_mbit'], 2)} Mbit/s "
        f"(offered {fmt(s['offered_load_mbit'], 2)})"
    )
    header = ("size bin", "sent", "deliv", "%", "p50 ms", "p99 ms", "max ms", "p99 all", "goodput")
    print(
        f"{header[0]:<11}{header[1]:>6}{header[2]:>7}{header[3]:>6}"
        + "".join(f"{h:>9}" for h in header[4:])
    )
    for b in s["bins"]:
        print(
            f"{b['bin']:<11}{b['sent']:>6}{b['delivered']:>7}{fmt(b['delivered_frac'] * 100, 0):>6}"
            f"{fmt(b['p50_ms']):>9}{fmt(b['p99_ms']):>9}{fmt(b['max_ms']):>9}"
            f"{fmt(b['p99_all_ms']):>9}"
            f"{fmt(b.get('goodput_mbit_p50'), 2) if 'goodput_mbit_p50' in b else '':>9}"
        )


def plot(runs: list[dict], summaries: list[dict], out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax in (ax1, ax2):
        ax.grid(True, color="#e1e0d9", linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color("#c3c2b7")
        ax.tick_params(colors="#52514e", labelsize=9)

    # Small-message latency distribution: the headline Homa claim. The fraction is of messages
    # sent, so a transport that loses messages tops out below 1.
    lo, hi = BINS[0][1], BINS[0][2]
    for i, run in enumerate(runs):
        lat = sorted(r["latency_ms"] for r in run["received"] if lo < r["size"] <= hi)
        n_sent = sum(1 for s in run["sent"] if lo < s["size"] <= hi) or len(lat)
        if not lat:
            continue
        ys = [(k + 1) / n_sent for k in range(len(lat))]
        ax1.plot(
            lat, ys, color=SERIES_COLORS[i % len(SERIES_COLORS)], linewidth=2, label=run["label"]
        )
    ax1.set_xscale("log")
    ax1.set_xlabel("one-way latency, ms (log)", color="#52514e")
    ax1.set_ylabel("fraction of messages", color="#52514e")
    ax1.set_title(f"Messages {BINS[0][0]}: latency CDF", fontsize=10, loc="left")
    ax1.legend(frameon=False, fontsize=9)

    # P99 by size bin (lost messages counted as timeouts), grouped bars. A bin whose P99 falls on
    # a lost message is drawn to the top of the axis and labelled "lost".
    width = 0.8 / max(1, len(summaries))
    finite = [
        b["p99_all_ms"]
        for s in summaries
        for b in s["bins"]
        if not math.isnan(b["p99_all_ms"]) and not math.isinf(b["p99_all_ms"])
    ]
    top = max(finite) * 3 if finite else 1.0
    for i, s in enumerate(summaries):
        xs = [j + i * width for j in range(len(BINS))]
        vals = [b["p99_all_ms"] for b in s["bins"]]
        ys = [0 if math.isnan(v) else (top if math.isinf(v) else v) for v in vals]
        ax2.bar(
            xs,
            ys,
            width=width * 0.92,
            color=SERIES_COLORS[i % len(SERIES_COLORS)],
            label=s["label"],
        )
        for x, v in zip(xs, vals, strict=True):
            if math.isinf(v):
                ax2.text(x, top, "lost", ha="center", va="bottom", fontsize=7, color="#52514e")
    ax2.set_xticks([j + width * (len(summaries) - 1) / 2 for j in range(len(BINS))])
    ax2.set_xticklabels([b[0] for b in BINS])
    ax2.set_yscale("log")
    ax2.set_ylabel("P99 one-way latency, lost = timeout, ms (log)", color="#52514e")
    ax2.set_title("Tail latency by message size", fontsize=10, loc="left")
    ax2.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"\nplot written to {out}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dirs", nargs="+", type=Path)
    p.add_argument("--plot", type=Path, help="write a comparison figure (PNG)")
    a = p.parse_args()
    missing = [str(d) for d in a.dirs if not (d / "meta.json").exists()]
    if missing:
        p.error(f"not an experiment results directory: {', '.join(missing)}")
    runs = [load_run(d) for d in a.dirs]
    summaries = []
    for run in runs:
        s = summarize(run)
        summaries.append(s)
        (run["path"] / "summary.json").write_text(json.dumps(s, indent=1))
        print_summary(s)
    if a.plot:
        plot(runs, summaries, a.plot)
    return 0


if __name__ == "__main__":
    sys.exit(main())

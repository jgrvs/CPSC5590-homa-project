#!/usr/bin/env python3
"""Summarize the incoming-budget sweep (experiments/run_budget_sweep.sh).

    python3 experiments/budget_report.py results/budget [--figure PREFIX]

Expects <root>/<setting>/seed<k>_r<n>/. For each setting it reports the median over all its
runs (the Runs column gives the count) and the range (min-max) of: switch drops at priority 0
and in total, duplicate data received, the peak of incoming bytes, incast burst completion time,
P99 latency by message size (lost messages count as timeouts), throughput and delivered
messages. The table goes to stdout and <root>/budget_table.md, one row per run to
<root>/budget_runs.csv, and with --figure a PNG and PDF of drops, duplicates and burst time per
setting.
"""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import analyze
import incast_report
from final_report import fmt_cell, median_range

SETTINGS = {
    "off": "no budget",
    "cap40k": "budget 40 KB",
    "cap60k": "budget 60 KB",
    "cap80k": "budget 80 KB",
    "cap120k": "budget 120 KB",
    "overcommit2": "overcommit 2",
    "autocutoffs": "computed cutoffs",
}
# (key, column title, unit) in table order; units as in final_report.fmt_value.
METRICS = [
    ("drops_p0", "Drops, priority 0", "n"),
    ("drops", "Drops, all", "n"),
    ("dup_kb", "Duplicates, KB", "n"),
    ("peak_kb", "Peak incoming, KB", "n"),
    ("burst_p50", "Burst time P50", "ms"),
    ("small_p99", "Small P99", "ms"),
    ("medium_p99", "Medium P99", "ms"),
    ("large_p99", "Large P99", "ms"),
    ("throughput", "Throughput", "Mbit/s"),
    ("delivered_pct", "Delivered", "%"),
]


def run_metrics(path: Path) -> dict:
    run = analyze.load_run(path)
    s = analyze.summarize(run)
    bins = {b["bin"]: b for b in s["bins"]}
    small, _, medium, large = (bins[name] for name, _, _ in analyze.BINS)
    bands = json.loads((path / "qdisc_stats.json").read_text()).get("bands", {})
    rx = json.loads((path / "receiver_stats.json").read_text())
    peak = rx.get("rx_peak_incoming")
    return {
        "drops_p0": bands.get("0", {}).get("dropped", 0),
        "drops": sum(b["dropped"] for b in bands.values()),
        "dup_kb": rx.get("rx_duplicate_bytes", 0) / 1e3,
        "peak_kb": peak / 1e3 if peak is not None else math.nan,
        "burst_p50": incast_report.summarize(path)["burst_p50_ms"],
        "small_p99": small["p99_all_ms"],
        "medium_p99": medium["p99_all_ms"],
        "large_p99": large["p99_all_ms"],
        "throughput": s["throughput_mbit"],
        "delivered_pct": 100 * s["messages_delivered"] / s["messages_sent"],
        "commit": run["meta"].get("commit", "unknown"),
    }


def collect(root: Path) -> list[dict]:
    rows = []
    for setting in SETTINGS:
        for d in sorted((root / setting).glob("seed*_r*")):
            if not (d / "summary.json").exists():
                continue  # unfinished
            m = run_metrics(d)
            seed, _, rep = d.name[4:].partition("_r")
            m.update(setting=setting, seed=seed, run=rep)
            rows.append(m)
    return rows


def table(rows: list[dict]) -> str:
    out = [
        "Median over all runs of a setting (the Runs column), range (min–max) in parentheses.",
        "P99 counts lost messages as timeouts. Small ≤ 1.4 KB, medium 15–100 KB, large > 100 KB.",
        "",
        "| Setting | Runs | " + " | ".join(t for _, t, _ in METRICS) + " |",
        "|---" * (len(METRICS) + 2) + "|",
    ]
    for setting, label in SETTINGS.items():
        rs = [r for r in rows if r["setting"] == setting]
        if rs:
            cells = [fmt_cell([r[k] for r in rs], unit) for k, _, unit in METRICS]
            out.append(f"| {label} | {len(rs)} | " + " | ".join(cells) + " |")
    return "\n".join(out)


SHORT = {
    "off": "no budget",
    "cap40k": "40 KB",
    "cap60k": "60 KB",
    "cap80k": "80 KB",
    "cap120k": "120 KB",
    "overcommit2": "overcommit 2",
    "autocutoffs": "computed\ncutoffs",
}


def figure(rows: list[dict], prefix: str) -> None:
    """Drops, duplicates and burst time per setting, one bar per seed (median of its runs,
    whiskers: min-max). Seeds differ a lot in load, so pooling them would hide the effect."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    ink, grid = "#52514e", "#e1e0d9"
    plt.rcParams.update(
        {
            "font.size": 8,
            "axes.edgecolor": ink,
            "axes.labelcolor": ink,
            "xtick.color": ink,
            "ytick.color": ink,
        }
    )
    settings = [s for s in SETTINGS if any(r["setting"] == s for r in rows)]
    seeds = sorted({r["seed"] for r in rows})
    panels = [
        ("drops_p0", "switch drops at priority 0 (log scale)", True),
        ("dup_kb", "duplicate data received, KB", False),
        ("burst_p50", "incast burst time P50, ms", False),
    ]
    fig, axes = plt.subplots(len(panels), 1, figsize=(7.2, 6.6), sharex=True)
    width = 0.8 / len(seeds)
    for ax, (key, title, log) in zip(axes, panels, strict=True):
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.grid(True, axis="y", color=grid, linewidth=0.6)
        ax.set_axisbelow(True)
        for i, seed in enumerate(seeds):
            xs, meds, lows, highs = [], [], [], []
            for j, setting in enumerate(settings):
                vals = [r[key] for r in rows if r["setting"] == setting and r["seed"] == seed]
                med, lo, hi = median_range(vals)
                xs.append(j + (i - (len(seeds) - 1) / 2) * width)
                meds.append(med)
                lows.append(med - lo)
                highs.append(hi - med)
            # A zero has no place on a log axis: no bar, a "0" label instead (below).
            plotted = [math.nan if log and m == 0 else m for m in meds]
            ax.bar(
                xs,
                plotted,
                width=width * 0.9,
                color=analyze.SERIES_COLORS[i],
                label=f"seed {seed}",
            )
            ax.errorbar(
                xs,
                plotted,
                yerr=[lows, highs],
                fmt="none",
                ecolor=ink,
                elinewidth=0.7,
                capsize=1.5,
            )
            if log:
                for x, m in zip(xs, meds, strict=True):
                    if m == 0:
                        ax.text(x, 1.15, "0", ha="center", va="bottom", fontsize=7, color=ink)
        if log:
            ax.set_yscale("log")
            ax.set_ylim(0.8, None)
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        else:
            ax.set_ylim(0, None)
        ax.set_title(title, fontsize=8, loc="left", color=ink)
    axes[-1].set_xticks(range(len(settings)))
    axes[-1].set_xticklabels([SHORT[s] for s in settings])
    axes[0].legend(
        frameon=False, ncol=len(seeds), loc="lower right", bbox_to_anchor=(1.0, 1.08), fontsize=8
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(f"{prefix}.{ext}", dpi=200)
    plt.close(fig)
    print(f"figure written to {prefix}.png and .pdf")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("root", type=Path)
    p.add_argument("--figure", help="output prefix for the PNG and PDF figure")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    rows = collect(a.root)
    if not rows:
        p.error(f"no runs found under {a.root}")
    commits = sorted({r["commit"] for r in rows})
    text = f"Runs: {len(rows)}; code version(s): {', '.join(commits)}\n\n" + table(rows)
    print(text)
    (a.root / "budget_table.md").write_text(text + "\n", encoding="utf-8")
    keys = ["setting", "seed", "run", "commit"] + [k for k, _, _ in METRICS]
    with open(a.root / "budget_runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    if a.figure:
        figure(rows, a.figure)
    return 0


if __name__ == "__main__":
    sys.exit(main())

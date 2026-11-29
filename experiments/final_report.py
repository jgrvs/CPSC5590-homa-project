#!/usr/bin/env python3
"""Combine the final comparison runs into tables and figures for the report.

    python3 experiments/final_report.py results/final [--figures DIR]

Expects the layout experiments/run_final.sh writes: <root>/<condition>/<transport>/seed<k>/.
For every condition and transport it reports the median over seeds and the range (min-max) of:
delivered messages, small-message P50 and P99, P99 of medium and large messages, large-message
goodput, throughput and switch drops (plus burst completion time for incast).

All P99 values count lost messages as timeouts (see analyze.percentile_with_lost): a message
that never arrived is infinitely late, shown as "lost". The tables go to stdout and to
<root>/final_tables.md, one row per run to <root>/final_runs.csv; --figures writes PNG and PDF
figures.
"""

import argparse
import csv
import json
import math
import statistics
import sys
import textwrap
from pathlib import Path

import analyze
import incast_report

CONDITIONS = {
    "base": "No loss, 4 ms RTT",
    "loss1": "1% loss",
    "loss3": "3% loss",
    "incast8": "Incast, 8 senders",
    "rtt100": "100 ms RTT",
    "rtt100_loss1": "100 ms RTT and 1% loss",
}
TRANSPORTS = {
    "tcp": "TCP (stream)",
    "tcp_permsg": "TCP (per message)",
    "homa_baseline": "Mini-Homa baseline",
    "homa_lite": "homa_lite",
}
# (key, column title, unit) in table order. "ms" values print as ms or s; "n" as integers.
METRICS = [
    ("delivered_pct", "Delivered", "%"),
    ("small_p50", "Small P50", "ms"),
    ("small_p99", "Small P99", "ms"),
    ("medium_p99", "Medium P99", "ms"),
    ("large_p99", "Large P99", "ms"),
    ("large_goodput", "Large goodput", "Mbit/s"),
    ("throughput", "Throughput", "Mbit/s"),
    ("drops", "Switch drops", "n"),
]
INCAST_METRIC = ("burst_p50", "Burst time P50", "ms")


def run_metrics(path: Path) -> dict:
    """The per-run numbers the tables are built from."""
    run = analyze.load_run(path)
    s = analyze.summarize(run)
    bins = {b["bin"]: b for b in s["bins"]}
    small, mid, medium, large = (bins[name] for name, _, _ in analyze.BINS)
    qdisc = json.loads((path / "qdisc_stats.json").read_text())
    if qdisc.get("bands"):
        drops = sum(b["dropped"] for b in qdisc["bands"].values())
    else:
        drops = qdisc.get("bottleneck_drops", math.nan)
    m = {
        "sent": s["messages_sent"],
        "delivered": s["messages_delivered"],
        "delivered_pct": 100 * s["messages_delivered"] / s["messages_sent"],
        "failures": s["sender_reported_failures"],
        "small_p50": small["p50_ms"],
        "small_p99": small["p99_all_ms"],
        "mid_p99": mid["p99_all_ms"],
        "medium_p99": medium["p99_all_ms"],
        "large_p50": large["p50_ms"],
        "large_p99": large["p99_all_ms"],
        "large_goodput": large.get("goodput_mbit_p50", math.nan),
        "throughput": s["throughput_mbit"],
        "drops": drops,
        "commit": run["meta"].get("commit", "unknown"),
    }
    if run["meta"].get("args", {}).get("incast_every"):
        m["burst_p50"] = incast_report.summarize(path)["burst_p50_ms"]
    return m


def collect(root: Path) -> list[dict]:
    rows = []
    for cond in CONDITIONS:
        for transport in TRANSPORTS:
            for seed_dir in sorted((root / cond / transport).glob("seed*")):
                if not (seed_dir / "summary.json").exists():
                    continue  # unfinished: run_experiment writes summary.json last
                m = run_metrics(seed_dir)
                m.update(condition=cond, transport=transport, seed=seed_dir.name[4:])
                rows.append(m)
    return rows


def median_range(values: list[float]) -> tuple[float, float, float]:
    """Median, min and max, ignoring NaN; math.inf (lost) sorts last as it should."""
    v = sorted(x for x in values if not (isinstance(x, float) and math.isnan(x)))
    if not v:
        return math.nan, math.nan, math.nan
    return statistics.median(v), v[0], v[-1]


def fmt_value(x: float, unit: str) -> str:
    if isinstance(x, float) and math.isnan(x):
        return "-"
    if math.isinf(x):
        return "lost"
    if unit == "ms":
        if x >= 1000:
            return f"{x / 1000:.1f} s"
        return f"{x:.1f} ms" if x < 10 else f"{x:.0f} ms"
    if unit == "%":
        return f"{x:.1f}%"
    if unit == "n":
        return f"{x:.0f}"
    return f"{x:.2f}"


def fmt_cell(values: list[float], unit: str) -> str:
    med, lo, hi = median_range(values)
    if len(values) == 1 or lo == hi:
        return fmt_value(med, unit)
    return f"{fmt_value(med, unit)} ({fmt_value(lo, unit)}–{fmt_value(hi, unit)})"


def tables(rows: list[dict]) -> str:
    out = [
        "Median over seeds, with the range (min–max) in parentheses. P99 counts lost messages as",
        'timeouts ("lost" when the percentile falls on one). Small ≤ 1.4 KB, medium 15–100 KB,',
        "large > 100 KB.",
        "",
    ]
    for cond, cond_label in CONDITIONS.items():
        in_cond = [r for r in rows if r["condition"] == cond]
        if not in_cond:
            continue
        metrics = METRICS + ([INCAST_METRIC] if cond.startswith("incast") else [])
        seeds = sorted({r["seed"] for r in in_cond})
        out.append(f"### {cond_label} (seeds {', '.join(seeds)})")
        out.append("")
        out.append("| Transport | " + " | ".join(title for _, title, _ in metrics) + " |")
        out.append("|---" * (len(metrics) + 1) + "|")
        for transport, t_label in TRANSPORTS.items():
            rs = [r for r in in_cond if r["transport"] == transport]
            if not rs:
                continue
            cells = [fmt_cell([r[key] for r in rs], unit) for key, _, unit in metrics]
            out.append(f"| {t_label} | " + " | ".join(cells) + " |")
        out.append("")
    return "\n".join(out)


INK = "#52514e"  # axis text, error bars and the "lost" line
GRID = "#e1e0d9"


def time_tick(v: float, _pos: object = None) -> str:
    """Axis label for a time given in ms: "5 ms", "250 ms", "2.5 s"."""
    if v == 0:
        return "0"
    if v >= 1000:
        return f"{v / 1000:g} s"
    return f"{v:g} ms"


def figures(rows: list[dict], out_dir: Path) -> None:
    """One grouped bar chart per metric: median over seeds, whiskers from min to max.

    Lost values (a P99 that falls on a lost message) have no height, so they are drawn up to a
    labelled "lost (timed out)" line above the largest real value, in a lighter shade.
    Each figure is saved as PNG and as PDF (vector, for the LaTeX report).
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, LogLocator, MaxNLocator, NullFormatter

    plt.rcParams.update(
        {
            "font.size": 8,
            "axes.edgecolor": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "legend.fontsize": 8,
        }
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [{**r, "lost_pct": 100 - r["delivered_pct"]} for r in rows]
    conds = [c for c in CONDITIONS if any(r["condition"] == c for r in rows)]
    transports = [t for t in TRANSPORTS if any(r["transport"] == t for r in rows)]

    def panel(key: str, ylabel: str, filename: str, log: bool, time: bool, note: str = "") -> None:
        fig, ax = plt.subplots(figsize=(7.2, 3.0))
        ax.grid(True, axis="y", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        stats = {
            (c, t): median_range(
                [r[key] for r in rows if r["condition"] == c and r["transport"] == t]
            )
            for c in conds
            for t in transports
        }
        everything = [x for trio in stats.values() for x in trio if not math.isnan(x)]
        finite = [x for x in everything if not math.isinf(x)]
        any_lost = len(finite) < len(everything)
        peak = max(finite) if finite else 1.0
        lost_y = peak * (2.5 if log else 1.12)  # where lost values are drawn
        top = (lost_y * 1.9 if log else lost_y * 1.07) if any_lost else peak * (2 if log else 1.1)

        def cap(x: float) -> float:
            return lost_y if math.isinf(x) else x

        width = 0.8 / len(transports)
        for i, t in enumerate(transports):
            color = analyze.SERIES_COLORS[i]
            for j, c in enumerate(conds):
                med, lo, hi = stats[(c, t)]
                if math.isnan(med):
                    continue
                x = j + i * width
                y = cap(med)
                ax.bar(
                    x,
                    y,
                    width=width * 0.9,
                    color=color,
                    alpha=0.4 if math.isinf(med) else 1.0,
                    label=TRANSPORTS[t] if j == 0 else None,
                )
                if y == 0 and hi > 0:
                    # No bar to hang the whisker on: a dot in the series colour says whose it is.
                    ax.plot(x, 0, "o", color=color, markersize=3.5, clip_on=False, zorder=3)
                if lo != hi:
                    ax.errorbar(
                        x,
                        y,
                        yerr=[[y - cap(lo)], [cap(hi) - y]],
                        fmt="none",
                        ecolor=INK,
                        elinewidth=0.7,
                        capsize=1.8,
                        capthick=0.7,
                    )
        if any_lost:
            ax.axhline(lost_y, color=INK, linewidth=0.6)
            ax.text(
                1.0,
                lost_y,
                "lost (timed out) ",
                transform=ax.get_yaxis_transform(),
                ha="right",
                va="bottom",
                fontsize=7,
                color=INK,
            )
        ax.set_xticks([j + width * (len(transports) - 1) / 2 for j in range(len(conds))])
        # Wrap long condition names so neighbouring labels do not run into each other.
        ax.set_xticklabels([textwrap.fill(CONDITIONS[c], 14) for c in conds])
        ax.tick_params(axis="x", length=0)
        if log:
            ax.set_yscale("log")
            ax.set_ylim(min(finite) / 1.8, top)
            ax.yaxis.set_major_locator(LogLocator(base=10))
            ax.yaxis.set_minor_formatter(NullFormatter())
        else:
            ax.set_ylim(0, top)
            ax.yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 5, 10]))
        if time:
            ax.yaxis.set_major_formatter(FuncFormatter(time_tick))
        if any_lost:
            # Nothing above the "lost" line is a measured value: end the axis and its ticks there.
            bottom = ax.get_ylim()[0]

            def below_line(ticks):
                return [t for t in ticks if bottom <= t <= lost_y]

            ax.set_yticks(below_line(ax.get_yticks()))
            if log:
                ax.set_yticks(below_line(ax.get_yticks(minor=True)), minor=True)
            ax.set_ylim(bottom, top)
            ax.spines["left"].set_bounds(bottom, lost_y)
        ax.set_ylabel(ylabel)
        if note:
            ax.text(0.005, 0.97, note, transform=ax.transAxes, va="top", fontsize=7, color=INK)
        # Legend above the plot, where it cannot cover bars or labels.
        ax.legend(
            frameon=False, ncol=len(transports), loc="lower center", bbox_to_anchor=(0.5, 1.02)
        )
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(out_dir / f"{filename}.{ext}", dpi=200)
        plt.close(fig)
        print(f"figure written to {out_dir / filename}.png and .pdf")

    panel("small_p99", "small-message P99 (log scale)", "final_small_p99", log=True, time=True)
    panel("large_p99", "large-message P99", "final_large_p99", log=False, time=True)
    panel("throughput", "throughput, Mbit/s", "final_throughput", log=False, time=False)
    panel(
        "lost_pct",
        "messages lost, %",
        "final_lost",
        log=False,
        time=False,
        note="no bar: no messages lost in most seeds; whiskers: min-max over seeds",
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("root", type=Path)
    p.add_argument("--figures", type=Path, help="directory for PNG figures")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # the tables use characters like "≤" and "–"
    rows = collect(a.root)
    if not rows:
        p.error(f"no runs found under {a.root}")
    commits = sorted({r["commit"] for r in rows})
    note = f"Runs: {len(rows)}; code version(s): {', '.join(commits)}"
    if len(commits) > 1 or any(c.endswith("-dirty") or c == "unknown" for c in commits):
        note += "  (WARNING: runs are not all from one clean commit)"
    text = note + "\n\n" + tables(rows)
    print(text)
    (a.root / "final_tables.md").write_text(text + "\n", encoding="utf-8")
    keys = ["condition", "transport", "seed", "commit", "sent", "delivered", "failures"] + [
        k
        for k in rows[0]
        if k not in {"condition", "transport", "seed", "commit", "sent", "delivered", "failures"}
    ]
    with open(a.root / "final_runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=keys + ["burst_p50"],
            extrasaction="ignore",
            restval="",
            lineterminator="\n",
        )
        w.writeheader()
        w.writerows(rows)
    if a.figures:
        figures(rows, a.figures)
    return 0


if __name__ == "__main__":
    sys.exit(main())

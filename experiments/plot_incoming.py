"""Plot a homa_lite run's incoming bytes over time, with the incast bursts and one queue's size.

    python3 experiments/plot_incoming.py RUN_DIR OUT_PREFIX     (writes OUT_PREFIX.png and .pdf)

RUN_DIR is a homa_lite run made with --incast-every; it needs receiver_incoming.csv (written by
homa_app.py for homa_lite) and the senders' sender_*.jsonl. "Incoming" is what the receiver has
granted (or a sender sent unscheduled) but not yet received, summed over all messages; the second
line is the part held by demoted messages, granted earlier and then pushed out of SRPT's top
`overcommit` by shorter ones (see Receiver.incoming_bytes).
Bursts are found as messages of the incast size (50 KB by default, --incast-size) sent together.
"""

import csv
import glob
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, GRID, BURST = "#52514e", "#e1e0d9", "#c3c2b7"

run, out = Path(sys.argv[1]), Path(sys.argv[2])
args = json.loads((run / "meta.json").read_text())["args"]
incast_size = args.get("incast_size", 50_000)
queue_packets = args.get("queue", 100)  # per priority band
queue_kb = queue_packets * 1400 / 1e3  # full-size packets

rows = list(csv.DictReader(open(run / "receiver_incoming.csv")))
t0 = float(rows[0]["t_s"])
ts = [float(r["t_s"]) - t0 for r in rows]
total = [int(r["incoming_bytes"]) / 1e3 for r in rows]
demoted = [int(r["demoted_bytes"]) / 1e3 for r in rows]

bursts = []
for f in glob.glob(str(run / "sender_*.jsonl")):
    for line in open(f):
        r = json.loads(line)
        if r["size"] == incast_size and r.get("t_send_ns"):
            bursts.append(r["t_send_ns"] / 1e9 - t0)
bursts.sort()
starts = [b for i, b in enumerate(bursts) if i == 0 or b - bursts[i - 1] > 0.5]

plt.rcParams.update(
    {
        "font.size": 8,
        "axes.edgecolor": INK,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
    }
)
fig, ax = plt.subplots(figsize=(7.2, 3.0))
for side in ("top", "right"):
    ax.spines[side].set_visible(False)
ax.grid(True, axis="y", color=GRID, linewidth=0.6)
ax.set_axisbelow(True)
for i, b in enumerate(starts):
    ax.axvline(b, color=BURST, linewidth=0.8, zorder=0, label="incast burst" if i == 0 else None)
ax.step(ts, total, where="post", color="#2a78d6", linewidth=0.9, label="all messages")
ax.step(
    ts,
    demoted,
    where="post",
    color="#eb6834",
    linewidth=0.9,
    label="demoted messages (granted, then pushed out of SRPT's top 4)",
)
ax.axhline(
    queue_kb,
    color=INK,
    linewidth=0.8,
    label=f"one priority queue ({queue_packets} packets, {queue_kb:.0f} KB)",
)
top = max(max(total), queue_kb) * 1.12
ax.set_ylim(0, top)
ax.set_xlim(0, ts[-1])
ax.set_xlabel("time, s")
ax.set_ylabel("granted, not yet received, KB")
# Legend above the plot, in two rows, so nothing is drawn over the data.
ax.legend(frameon=False, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.02))
fig.tight_layout()
for ext in ("png", "pdf"):
    fig.savefig(f"{out}.{ext}", dpi=200)
print(f"written {out}.png and .pdf")

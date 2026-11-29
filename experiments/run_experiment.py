#!/usr/bin/env python3
"""Run one measurement: build the incast topology, run the workload, collect results.

Run as root inside the dev container, e.g.

    python3 experiments/run_experiment.py --transport homa_baseline --out results/homa
    python3 experiments/run_experiment.py --transport tcp --out results/tcp
    python3 experiments/analyze.py results/homa results/tcp

Results directory contents: meta.json (parameters, commit), receiver.jsonl (one line per
delivered message with its one-way latency), sender_N.jsonl (one line per message the sender
attempted), *_stats.json, qdisc_stats.json (per-band switch counters), and the hosts' logs.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from cutoffs import apply_auto_cutoffs
from homa_app import load_config
from mininet.log import setLogLevel
from priority_qdisc import band_stats, install_priority_qdisc, qdisc_drops
from topology import build_net
from workload import Workload, offered_load_bps

ROOT = Path(__file__).resolve().parent.parent
GRACE = 8.0  # seconds senders wait for stragglers after the schedule ends


def git_commit() -> str:
    """Short commit hash, with "-dirty" if the working tree differs from it.

    Untracked files count too (results/ is git-ignored), so a run of code that was never
    committed cannot be mistaken for a run of the commit.
    """
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True
        ).strip()
        status = subprocess.check_output(
            ["git", "-C", str(ROOT), "status", "--porcelain"], text=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return commit + ("-dirty" if status.strip() else "")


def host_cmd(script: str, *args: str, env: str = "") -> str:
    argv = " ".join(f"'{x}'" for x in args)
    return (
        f"cd '{ROOT}' && {env} PYTHONPATH=src:experiments exec python3 experiments/{script} {argv}"
    )


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--transport", choices=["homa_baseline", "homa_lite", "tcp"], required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--senders", type=int, default=4)
    p.add_argument("--duration", type=float, default=20.0)
    p.add_argument("--rate", type=float, default=10.0, help="messages/s per sender")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--incast-every", type=float, default=0.0)
    p.add_argument("--incast-size", type=int, default=50_000)
    p.add_argument("--bw", type=float, default=10.0, help="bottleneck Mbit/s")
    p.add_argument("--edge-bw", type=float, default=100.0)
    p.add_argument("--delay", default="1ms", help="per-link one-way delay")
    p.add_argument("--loss", type=float, default=0.0, help="bottleneck link loss, percent")
    p.add_argument("--queue", type=int, default=100, help="bottleneck queue, packets (per band)")
    p.add_argument("--no-priority", action="store_true", help="plain FIFO on the bottleneck")
    p.add_argument("--tcp-mode", choices=["stream", "per-message"], default="stream")
    p.add_argument(
        "--homa-config",
        default="",
        help="HomaConfig overrides, e.g. rtt_bytes=5000,resend_interval=0.1",
    )
    p.add_argument("--port", type=int, default=9000)
    p.add_argument("--trace", action="store_true", help="write per-packet traces (Homa only)")
    p.add_argument("--pcap", action="store_true", help="tcpdump on rx-eth0 and s1-eth0")
    p.add_argument(
        "--auto-cutoffs",
        action="store_true",
        help="compute unsched_cutoffs automatically for homa only",
    )
    a = p.parse_args()

    if a.auto_cutoffs and a.transport == "tcp":
        p.error("--auto-cutoffs is only meaningful for Homa transports")

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    w = Workload(
        seed=a.seed,
        duration=a.duration,
        rate=a.rate,
        incast_every=a.incast_every,
        incast_size=a.incast_size,
    )
    load = offered_load_bps(w, a.senders)
    if a.transport == "homa_lite" and "link_mbps" not in a.homa_config:
        # homa_lite sizes its grant window from its own link rate: tell it the bottleneck's.
        a.homa_config = ",".join(filter(None, [a.homa_config, f"link_mbps={a.bw:g}"]))
    if a.auto_cutoffs:
        a.homa_config = apply_auto_cutoffs(a.homa_config, a.transport, w, a.senders)
    meta = {
        "args": vars(a),
        "workload": json.loads(w.to_json()),
        "offered_load_mbit": load / 1e6,
        "offered_load_fraction": load / (a.bw * 1e6),
        "commit": git_commit(),
        "priority_queues": a.transport != "tcp" and not a.no_priority,
        "homa_config": a.homa_config,
        "unsched_cutoffs": (
            None
            if a.transport == "tcp"
            else list(load_config(a.transport, a.homa_config).unsched_cutoffs)
        ),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    print(
        f"offered load {load / 1e6:.2f} Mbit/s ({meta['offered_load_fraction']:.0%} of bottleneck)"
    )

    # Let the transports ask for big socket buffers (the kernel silently caps at these).
    # Docker hides these sysctls on some hosts; then the kernel default (~200 KB) applies.
    for key in ("net.core.rmem_max", "net.core.wmem_max"):
        if Path("/proc/sys/" + key.replace(".", "/")).exists():
            subprocess.run(["sysctl", "-q", "-w", f"{key}=8388608"])

    setLogLevel("warning")
    net = build_net(
        senders=a.senders,
        edge_bw=a.edge_bw,
        bottleneck_bw=a.bw,
        delay=a.delay,
        loss=a.loss,
        queue=a.queue,
    )
    net.start()
    net.staticArp()  # keep neighbor resolution out of the measurements
    procs = []
    logs = []
    try:
        rx, sw = net.get("rx", "sw1")
        link = net.linksBetween(rx, sw)[0]
        sw_intf = (link.intf2 if link.intf1.node is rx else link.intf1).name
        if meta["priority_queues"]:
            install_priority_qdisc(sw, sw_intf, a.bw, a.delay, a.loss, a.queue)

        if a.pcap:
            for node in (rx, net.get("s1")):
                intf = node.defaultIntf().name
                node.cmd(f"tcpdump -i {intf} -s 128 -w '{out / f'{intf}.pcap'}' > /dev/null 2>&1 &")
            time.sleep(1.0)
        app = "tcp_app.py" if a.transport == "tcp" else "homa_app.py"
        impl = [] if a.transport == "tcp" else ["--impl", a.transport, "--config", a.homa_config]
        start_ns = time.monotonic_ns() + int(2e9)
        until_ns = start_ns + int((a.duration + GRACE + 2) * 1e9)

        def trace_env(name):
            if a.trace and a.transport != "tcp":
                return f"HOMA_TRACE='{out / f'trace_{name}.txt'}'"
            return ""

        def launch(node, cmd, name):
            f = open(out / f"{name}.log", "w")
            logs.append(f)
            procs.append(
                (name, node.popen(["bash", "-c", cmd], stdout=f, stderr=subprocess.STDOUT))
            )

        launch(
            rx,
            host_cmd(
                app,
                "receiver",
                *impl,
                "--port",
                str(a.port),
                "--until-ns",
                str(until_ns),
                "--out",
                str(out),
                "--workload",
                w.to_json(),
                env=trace_env("receiver"),
            ),
            "receiver",
        )
        time.sleep(0.5)
        for i in range(a.senders):
            extra = ["--mode", a.tcp_mode] if a.transport == "tcp" else []
            launch(
                net.get(f"s{i + 1}"),
                host_cmd(
                    app,
                    "sender",
                    *impl,
                    "--dest",
                    f"{rx.IP()}:{a.port}",
                    "--index",
                    str(i),
                    "--start-ns",
                    str(start_ns),
                    "--grace",
                    str(GRACE),
                    "--out",
                    str(out),
                    "--workload",
                    w.to_json(),
                    *extra,
                    env=trace_env(f"sender_{i}"),
                ),
                f"sender_{i}",
            )
        print(f"running {a.transport} with {a.senders} senders for {a.duration:.0f} s ...")
        deadline = time.monotonic() + a.duration + GRACE + 15
        for name, proc in procs:
            try:
                rc = proc.wait(timeout=max(1.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                proc.kill()
                rc = "killed"
            print(f"  {name}: exit {rc}")
        if a.pcap:
            for node in (rx, net.get("s1")):
                node.cmd("pkill -INT tcpdump")
            time.sleep(1.0)
        qstats = {
            "bands": band_stats(sw, sw_intf) if meta["priority_queues"] else {},
            "bottleneck_drops": qdisc_drops(sw, sw_intf),
            "edge_drops": {
                f"s{i + 1}": qdisc_drops(net.get(f"s{i + 1}"), f"s{i + 1}-eth0")
                for i in range(a.senders)
            },
        }
        (out / "qdisc_stats.json").write_text(json.dumps(qstats, indent=1))
    finally:
        for _, proc in procs:
            if proc.poll() is None:
                proc.kill()
        for f in logs:
            f.close()
        net.stop()

    subprocess.run([sys.executable, str(ROOT / "experiments" / "analyze.py"), str(out)])
    return 0


if __name__ == "__main__":
    sys.exit(main())

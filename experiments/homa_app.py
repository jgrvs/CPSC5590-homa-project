#!/usr/bin/env python3
"""Measurement application over Mini-Homa. Run on Mininet hosts by run_experiment.py.

homa_app.py receiver --impl homa_baseline --port 9000 --until-ns T --out DIR --workload JSON
homa_app.py sender   --impl homa_baseline --dest IP:PORT --index I --start-ns T --out DIR ...
"""

import argparse
import importlib
import json
import logging
import sys
import time
from pathlib import Path

from common import (
    JsonlWriter,
    add_common_args,
    add_receiver_args,
    add_sender_args,
    make_payload,
    parse_dest,
    parse_stamp,
    sleep_until_ns,
    udp_counters,
)
from workload import Workload, schedule


def load_transport(impl: str):
    module = importlib.import_module(f"{impl}.transport")
    return module.Transport


def load_config(impl: str, overrides: str):
    """Build the implementation's HomaConfig with `key=value,key=value` overrides."""
    cfg_cls = importlib.import_module(f"{impl}.config").HomaConfig
    values = {}
    for item in filter(None, overrides.split(",")):
        key, _, raw = item.partition("=")
        default = getattr(cfg_cls, key)
        if isinstance(default, tuple):
            values[key] = tuple(int(part) for part in raw.split(":") if part)
        elif isinstance(default, float):
            values[key] = float(raw)
        else:
            values[key] = type(default)(int(raw))
    return cfg_cls(**values)


def run_receiver(a) -> int:
    Transport = load_transport(a.impl)
    out = JsonlWriter(Path(a.out) / "receiver.jsonl")
    t = Transport(("0.0.0.0", a.port), load_config(a.impl, a.config))
    count = 0
    try:
        while time.monotonic_ns() < a.until_ns:
            got = t.recv(timeout=0.25)
            if got is None:
                continue
            t_recv = time.monotonic_ns()
            src, data = got
            t_send, seq, sender = parse_stamp(data)
            count += 1
            out.write(
                {
                    "sender": sender,
                    "seq": seq,
                    "size": len(data),
                    "t_send_ns": t_send,
                    "t_recv_ns": t_recv,
                    "latency_ms": (t_recv - t_send) / 1e6,
                }
            )
    finally:
        out.close()
        stats = dict(t.stats, udp=udp_counters())
        if hasattr(t.receiver, "incoming_stats"):
            # homa_lite: the final peaks (the copy in t.stats is refreshed per DATA packet only).
            stats.update(t.receiver.incoming_stats())
        t.close()
        (Path(a.out) / "receiver_stats.json").write_text(json.dumps(stats, indent=1))
        # homa_lite also records its incoming bytes over time (see Receiver.incoming_bytes).
        trace = getattr(t.receiver, "incoming_trace", None)
        if trace:
            with open(Path(a.out) / "receiver_incoming.csv", "w") as f:
                f.write("t_s,incoming_bytes,demoted_bytes\n")
                f.writelines(f"{ts:.6f},{total},{demoted}\n" for ts, total, demoted in trace)
        print(f"receiver: {count} messages, stats {stats}")
    return 0


def run_sender(a) -> int:
    Transport = load_transport(a.impl)
    w = Workload.from_json(a.workload)
    plan = schedule(w, a.index)
    dest = parse_dest(a.dest)
    out = JsonlWriter(Path(a.out) / f"sender_{a.index}.jsonl")
    t = Transport(("0.0.0.0", 0), load_config(a.impl, a.config))
    inflight = []
    try:
        sleep_until_ns(a.start_ns)
        for seq, (offset, size) in enumerate(plan):
            sleep_until_ns(a.start_ns + int(offset * 1e9))
            t_send = time.monotonic_ns()
            msg = t.send(dest, make_payload(size, seq, a.index, t_send))
            inflight.append((seq, size, t_send, msg))
        deadline = time.monotonic() + a.grace
        for seq, size, t_send, msg in inflight:
            msg.wait(max(0.0, deadline - time.monotonic()))
            out.write(
                {
                    "seq": seq,
                    "size": size,
                    "t_send_ns": t_send,
                    "status": msg.state.value,
                    "error": msg.error,
                    "completion_ms": (msg.t_finish - msg.t_start) * 1e3 if msg.finished else None,
                }
            )
    finally:
        out.close()
        stats = dict(t.stats, udp=udp_counters())
        t.close()
        (Path(a.out) / f"sender_{a.index}_stats.json").write_text(json.dumps(stats, indent=1))
        done = sum(1 for *_, m in inflight if m.state.value == "completed")
        print(f"sender {a.index}: {done}/{len(inflight)} completed, stats {stats}")
    return 0


def main() -> int:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="role", required=True)
    r = sub.add_parser("receiver")
    r.add_argument("--impl", default="homa_baseline")
    r.add_argument("--config", default="", help="HomaConfig overrides: key=value,...")
    add_common_args(r)
    add_receiver_args(r)
    s = sub.add_parser("sender")
    s.add_argument("--impl", default="homa_baseline")
    s.add_argument("--config", default="", help="HomaConfig overrides: key=value,...")
    add_common_args(s)
    add_sender_args(s)
    a = p.parse_args()
    return run_receiver(a) if a.role == "receiver" else run_sender(a)


if __name__ == "__main__":
    sys.exit(main())

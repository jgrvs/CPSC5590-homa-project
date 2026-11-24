"""Shared pieces of the measurement applications.

Every message starts with a 16-byte stamp: the sender's `time.monotonic_ns()` at the moment the
application decided to send, a per-sender sequence number, and the sender index. All Mininet
hosts run on one kernel, so CLOCK_MONOTONIC is the same clock everywhere and the receiver can
compute one-way latency directly.
"""

import argparse
import json
import struct
import time
from pathlib import Path

STAMP = struct.Struct("!QIHxx")
STAMP_LEN = STAMP.size


def make_payload(size: int, seq: int, sender: int, t_send_ns: int) -> bytes:
    if size < STAMP_LEN:
        raise ValueError(f"message size {size} smaller than stamp")
    return STAMP.pack(t_send_ns, seq, sender) + bytes(
        (seq + i) & 0xFF for i in range(size - STAMP_LEN)
    )


def parse_stamp(data: bytes) -> tuple[int, int, int]:
    """Returns (t_send_ns, seq, sender)."""
    return STAMP.unpack_from(data)


def udp_counters() -> dict[str, int]:
    """UDP MIB counters of this network namespace (Linux): InDatagrams, RcvbufErrors, ..."""
    try:
        lines = Path("/proc/net/snmp").read_text().splitlines()
    except OSError:
        return {}
    rows = [line.split() for line in lines if line.startswith("Udp:")]
    if len(rows) < 2:
        return {}
    return dict(zip(rows[0][1:], map(int, rows[1][1:]), strict=True))


def sleep_until_ns(target_ns: int) -> None:
    while True:
        remaining = (target_ns - time.monotonic_ns()) / 1e9
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.002))


class JsonlWriter:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(path, "w")

    def write(self, record: dict) -> None:
        self._f.write(json.dumps(record) + "\n")

    def close(self) -> None:
        self._f.flush()
        self._f.close()


def add_common_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--out", required=True, help="results directory")
    p.add_argument("--workload", required=True, help="Workload as JSON (see workload.py)")


def add_sender_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--dest", required=True, help="receiver ip:port")
    p.add_argument("--index", type=int, required=True, help="sender index, for the schedule")
    p.add_argument(
        "--start-ns", type=int, required=True, help="monotonic_ns to start the schedule at"
    )
    p.add_argument("--grace", type=float, default=8.0, help="seconds to wait for stragglers")


def add_receiver_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--port", type=int, default=9000)
    p.add_argument("--until-ns", type=int, required=True, help="monotonic_ns to stop at")


def parse_dest(text: str) -> tuple[str, int]:
    host, port = text.rsplit(":", 1)
    return host, int(port)

#!/usr/bin/env python3
"""The same measurement application over TCP, for comparison.

Messages are length-prefixed frames. Two sender modes:
  stream       one connection per sender; messages queue behind each other in it (how most
               RPC frameworks multiplex a connection)
  per-message  a fresh connection per message, so messages never block each other but each
               pays a handshake

    tcp_app.py receiver --port 9000 --until-ns T --out DIR --workload JSON
    tcp_app.py sender --dest IP:PORT --index I --start-ns T --out DIR --workload JSON [--mode M]
"""

import argparse
import json
import queue
import socket
import struct
import sys
import threading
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
)
from workload import Workload, schedule

FRAME = struct.Struct("!I")


def frame(payload: bytes) -> bytes:
    return FRAME.pack(len(payload)) + payload


def read_exact(sock: socket.socket, n: int, stop: threading.Event | None = None) -> bytes | None:
    """Read exactly n bytes; None if the peer closes first or `stop` is set.

    The socket may have a timeout so the caller can notice `stop`. A timeout only means no
    bytes arrived for a while: keep what was already read and wait again. (Raising out of here
    on a timeout would discard a partly read frame and lose the stream's framing, so the
    message, and every later one on that connection, would never be recorded.)
    """
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(min(65536, n - len(buf)))
        except TimeoutError:
            if stop is not None and stop.is_set():
                return None
            continue
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


def run_receiver(a) -> int:
    out = JsonlWriter(Path(a.out) / "receiver.jsonl")
    lock = threading.Lock()
    count = [0]
    stop = threading.Event()

    def serve(conn: socket.socket) -> None:
        conn.settimeout(1.0)  # only so read_exact can notice `stop`
        try:
            while not stop.is_set():
                hdr = read_exact(conn, FRAME.size, stop)
                if hdr is None:
                    return
                (n,) = FRAME.unpack(hdr)
                data = read_exact(conn, n, stop)
                if data is None:
                    return
                t_recv = time.monotonic_ns()
                t_send, seq, sender = parse_stamp(data)
                with lock:
                    count[0] += 1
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
        except OSError:
            return
        finally:
            conn.close()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", a.port))
    srv.listen(1024)
    srv.settimeout(0.25)
    threads = []
    try:
        while time.monotonic_ns() < a.until_ns:
            try:
                conn, _ = srv.accept()
            except TimeoutError:
                continue
            th = threading.Thread(target=serve, args=(conn,), daemon=True)
            th.start()
            threads.append(th)
    finally:
        stop.set()
        srv.close()
        for th in threads:
            th.join(timeout=2)
        out.close()
        (Path(a.out) / "receiver_stats.json").write_text(json.dumps({"connections": len(threads)}))
        print(f"receiver: {count[0]} messages over {len(threads)} connections")
    return 0


def connect(dest) -> socket.socket:
    s = socket.create_connection(dest, timeout=10)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


def run_sender(a) -> int:
    w = Workload.from_json(a.workload)
    plan = schedule(w, a.index)
    dest = parse_dest(a.dest)
    out = JsonlWriter(Path(a.out) / f"sender_{a.index}.jsonl")
    records: dict[int, dict] = {}
    lock = threading.Lock()

    def record(seq, size, t_send, status, t_done=None, error=None):
        with lock:
            records[seq] = {
                "seq": seq,
                "size": size,
                "t_send_ns": t_send,
                "status": status,
                "error": error,
                "completion_ms": (t_done - t_send) / 1e6 if t_done else None,
            }

    if a.mode == "stream":
        q: queue.Queue = queue.Queue()
        conn = connect(dest)

        def writer():
            while True:
                item = q.get()
                if item is None:
                    return
                seq, size, t_send, payload = item
                try:
                    conn.sendall(frame(payload))
                    record(seq, size, t_send, "sent", time.monotonic_ns())
                except OSError as exc:
                    record(seq, size, t_send, "failed", error=str(exc))

        th = threading.Thread(target=writer, daemon=True)
        th.start()
        sleep_until_ns(a.start_ns)
        for seq, (offset, size) in enumerate(plan):
            sleep_until_ns(a.start_ns + int(offset * 1e9))
            t_send = time.monotonic_ns()
            q.put((seq, size, t_send, make_payload(size, seq, a.index, t_send)))
        q.put(None)
        th.join(timeout=a.grace)
        conn.close()
    else:
        threads = []

        def one(seq, size, t_send, payload):
            try:
                c = connect(dest)
                c.sendall(frame(payload))
                c.close()
                record(seq, size, t_send, "sent", time.monotonic_ns())
            except OSError as exc:
                record(seq, size, t_send, "failed", error=str(exc))

        sleep_until_ns(a.start_ns)
        for seq, (offset, size) in enumerate(plan):
            sleep_until_ns(a.start_ns + int(offset * 1e9))
            t_send = time.monotonic_ns()
            th = threading.Thread(
                target=one, args=(seq, size, t_send, make_payload(size, seq, a.index, t_send))
            )
            th.start()
            threads.append(th)
        deadline = time.monotonic() + a.grace
        for th in threads:
            th.join(timeout=max(0.0, deadline - time.monotonic()))

    for seq, (_, size) in enumerate(plan):
        rec = records.get(seq) or {
            "seq": seq,
            "size": size,
            "t_send_ns": None,
            "status": "failed",
            "error": "not sent before grace period ended",
            "completion_ms": None,
        }
        out.write(rec)
    out.close()
    sent = sum(1 for r in records.values() if r["status"] == "sent")
    print(f"sender {a.index}: {sent}/{len(plan)} sent ({a.mode})")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="role", required=True)
    r = sub.add_parser("receiver")
    add_common_args(r)
    add_receiver_args(r)
    s = sub.add_parser("sender")
    add_common_args(s)
    add_sender_args(s)
    s.add_argument("--mode", choices=["stream", "per-message"], default="stream")
    a = p.parse_args()
    return run_receiver(a) if a.role == "receiver" else run_sender(a)


if __name__ == "__main__":
    sys.exit(main())

"""tcp_app.read_exact: a stall in the middle of a frame must not lose the frame."""

import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))

from tcp_app import read_exact  # noqa: E402


def stalled_writer(sock: socket.socket, parts: list[bytes], pause: float) -> threading.Thread:
    def run():
        for i, part in enumerate(parts):
            if i:
                time.sleep(pause)
            sock.sendall(part)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th


def test_stall_longer_than_socket_timeout_keeps_partial_data():
    # The receiver's socket times out every 50 ms; the sender stops for 200 ms in the middle of
    # the frame. Before the fix the partly read bytes were thrown away on the timeout.
    a, b = socket.socketpair()
    with a, b:
        b.settimeout(0.05)
        writer = stalled_writer(a, [b"x" * 300, b"y" * 700], pause=0.2)
        assert read_exact(b, 1000, threading.Event()) == b"x" * 300 + b"y" * 700
        writer.join()


def test_frames_stay_aligned_after_a_stall():
    a, b = socket.socketpair()
    with a, b:
        b.settimeout(0.05)
        stalled_writer(a, [b"AAAA" + b"BB", b"BB" + b"CCCC"], pause=0.2).join()
        stop = threading.Event()
        assert read_exact(b, 4, stop) == b"AAAA"
        assert read_exact(b, 4, stop) == b"BBBB"
        assert read_exact(b, 4, stop) == b"CCCC"


def test_stop_ends_a_wait():
    a, b = socket.socketpair()
    with a, b:
        b.settimeout(0.05)
        stop = threading.Event()
        stop.set()
        assert read_exact(b, 10, stop) is None


def test_peer_close_returns_none():
    a, b = socket.socketpair()
    with b:
        a.sendall(b"abc")
        a.close()
        assert read_exact(b, 10, threading.Event()) is None

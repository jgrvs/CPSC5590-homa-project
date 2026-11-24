"""End-to-end over real UDP sockets on loopback."""

import os
import threading

import pytest

from homa_baseline import HomaConfig, OutState, Transport
from homa_baseline.receiver import Receiver
from homa_baseline.sender import Sender


@pytest.fixture
def pair():
    cfg = HomaConfig(sender_timeout=3.0, receiver_timeout=1.0)
    a = Transport(("127.0.0.1", 0), cfg)
    b = Transport(("127.0.0.1", 0), cfg)
    yield a, b
    a.close()
    b.close()


def test_small_message(pair):
    a, b = pair
    msg = a.send(b.local_addr, b"hello homa")
    got = b.recv(timeout=2)
    assert got == (a.local_addr, b"hello homa")
    assert msg.wait(2) and msg.state is OutState.COMPLETED


def test_large_message(pair):
    a, b = pair
    data = os.urandom(200_000)
    msg = a.send(b.local_addr, data)
    got = b.recv(timeout=5)
    assert got is not None and got[1] == data
    assert msg.wait(2)
    assert b.stats["rx_messages"] == 1


def test_many_small_messages_in_order_of_completion(pair):
    a, b = pair
    msgs = [a.send(b.local_addr, f"msg {i}".encode()) for i in range(200)]
    got = {b.recv(timeout=2)[1] for _ in range(200)}
    assert got == {f"msg {i}".encode() for i in range(200)}
    assert all(m.wait(2) for m in msgs)


def test_both_directions_concurrently(pair):
    a, b = pair
    data_ab = os.urandom(60_000)
    data_ba = os.urandom(80_000)
    results = {}

    def rx(t, key):
        results[key] = t.recv(timeout=5)

    threads = [
        threading.Thread(target=rx, args=(b, "b")),
        threading.Thread(target=rx, args=(a, "a")),
    ]
    for t in threads:
        t.start()
    m1 = a.send(b.local_addr, data_ab)
    m2 = b.send(a.local_addr, data_ba)
    for t in threads:
        t.join()
    assert results["b"][1] == data_ab and results["a"][1] == data_ba
    assert m1.wait(2) and m2.wait(2)


def test_unreachable_receiver_fails_after_timeout():
    cfg = HomaConfig(sender_timeout=0.3)
    with Transport(("127.0.0.1", 0), cfg) as a:
        # A port nobody listens on; ICMP unreachable or silence, either way no DONE.
        msg = a.send(("127.0.0.1", 1), b"nobody home")
        assert msg.wait(2) is False
        assert msg.state is OutState.FAILED


def test_recv_timeout_returns_none(pair):
    a, _ = pair
    assert a.recv(timeout=0.05) is None


def test_subclass_swaps_state_machines():
    """homa_lite extends the baseline by overriding the class attributes, not __init__."""
    seen = []

    class TracingReceiver(Receiver):
        def on_packet(self, src, pkt):
            seen.append(type(pkt).__name__)
            return super().on_packet(src, pkt)

    class LiteTransport(Transport):
        receiver_cls = TracingReceiver

    with LiteTransport(("127.0.0.1", 0)) as b, Transport(("127.0.0.1", 0)) as a:
        assert isinstance(b.receiver, TracingReceiver) and type(b.sender) is Sender
        msg = a.send(b.local_addr, b"x" * 3000)
        assert b.recv(timeout=2)[1] == b"x" * 3000 and msg.wait(2)
    assert "DataPacket" in seen

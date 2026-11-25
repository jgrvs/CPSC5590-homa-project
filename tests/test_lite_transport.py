"""homa_lite over real UDP sockets (loopback): wire format and the PING/UNKNOWN path end to end."""

import socket
import time

import pytest

from homa_lite import HomaConfig, OutState, Transport
from homa_lite.protocol import (
    DataPacket,
    DonePacket,
    PingPacket,
    ProtocolError,
    UnknownPacket,
    decode,
    encode,
)
from homa_lite.receiver import Receiver
from homa_lite.sender import Sender

FAST = HomaConfig(ping_interval=0.1, sender_timeout=2.0)


@pytest.mark.parametrize(
    "pkt",
    [PingPacket(7), UnknownPacket(2**32 - 1), DonePacket(1), DataPacket(1, 3, 0, 3, b"abc")],
)
def test_encode_decode_roundtrip(pkt):
    assert decode(encode(pkt)) == pkt


def test_ping_with_a_body_is_rejected():
    with pytest.raises(ProtocolError):
        decode(encode(PingPacket(1)) + b"x")


def test_transport_uses_lite_state_machines():
    with Transport(("127.0.0.1", 0)) as t:
        assert isinstance(t.sender, Sender) and isinstance(t.receiver, Receiver)
        assert isinstance(t.config, HomaConfig) and t.config.ping_interval > 0


def test_message_sent_before_receiver_exists_is_delivered_after_unknown():
    # Nobody listens on the port when the message goes out, so its only packet is lost and the
    # receiver never hears of it. Once a receiver binds the port, the sender's PING gets UNKNOWN
    # and the message is sent again. The baseline would report this message as failed.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    with Transport(("127.0.0.1", 0), FAST) as tx:
        msg = tx.send(("127.0.0.1", port), b"hello after a loss")
        time.sleep(0.05)
        with Transport(("127.0.0.1", port), FAST) as rx:
            got = rx.recv(timeout=1.5)
            assert got is not None and got[1] == b"hello after a loss"
            assert msg.wait(1.0) and msg.state is OutState.COMPLETED
            assert rx.stats["rx_pings"] >= 1
            assert rx.recv(timeout=0.3) is None  # delivered once


def test_unreachable_receiver_still_fails():
    with Transport(("127.0.0.1", 0), HomaConfig(ping_interval=0.05, sender_timeout=0.4)) as tx:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        msg = tx.send(("127.0.0.1", port), b"x")
        assert msg.wait(2.0) is False and msg.state is OutState.FAILED

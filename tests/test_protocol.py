import pytest

from homa_baseline import protocol
from homa_baseline.protocol import (
    BusyPacket,
    DataPacket,
    DonePacket,
    GrantPacket,
    ProtocolError,
    ResendPacket,
    decode,
    encode,
)


@pytest.mark.parametrize(
    "pkt",
    [
        DataPacket(7, 5000, 1400, 1400, b"x" * 1400),
        DataPacket(1, 10, 0, 10, b"0123456789"),
        DataPacket(2, 100, 0, 100, b""),
        GrantPacket(7, 20000, 3),
        ResendPacket(7, 2800, 1400, 2),
        BusyPacket(7),
        DonePacket(2**32 - 1),
    ],
)
def test_roundtrip(pkt):
    assert decode(encode(pkt)) == pkt


def test_data_header_size():
    assert protocol.DATA_HEADER_LEN == 18
    assert len(encode(DataPacket(1, 1400, 0, 1400, b"x" * 1400))) == 1418


@pytest.mark.parametrize(
    "buf",
    [
        b"",
        b"\x01",
        bytes([2, 1, 0, 0, 0, 1]),  # wrong version
        bytes([1, 99, 0, 0, 0, 1]),  # unknown type
        bytes([1, 1, 0, 0, 0, 1, 0, 0]),  # truncated DATA header
        bytes([1, 2, 0, 0, 0, 1, 0, 0, 0]),  # truncated GRANT
        bytes([1, 4, 0, 0, 0, 1, 0xFF]),  # BUSY with a body
    ],
)
def test_malformed(buf):
    with pytest.raises(ProtocolError):
        decode(buf)

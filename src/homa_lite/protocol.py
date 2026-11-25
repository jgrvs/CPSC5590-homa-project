"""homa_lite wire format: the baseline's five packets plus PING and UNKNOWN.

    PING     (no fields)  sender heard nothing about this message for a while: what is its state?
    UNKNOWN  (no fields)  receiver has no state for this message: send it again from the start

Both are just the 6-byte common header (version, type, message id), like BUSY and DONE. The
baseline packets are re-exported unchanged, so `homa_lite.protocol` is the one module to import
packet types from.
"""

import struct
from dataclasses import dataclass

from homa_baseline import protocol as base
from homa_baseline.protocol import (  # noqa: F401  (re-exported)
    COMMON_HEADER_LEN,
    VERSION,
    Addr,
    BusyPacket,
    DataPacket,
    DonePacket,
    GrantPacket,
    ProtocolError,
    ResendPacket,
)

# New type codes, after the baseline's DATA=1 .. DONE=5.
PING = 6
UNKNOWN = 7

_COMMON = struct.Struct("!BBI")  # version, type, msg_id (same layout as the baseline)


@dataclass(frozen=True)
class PingPacket:
    msg_id: int


@dataclass(frozen=True)
class UnknownPacket:
    msg_id: int


Packet = base.Packet | PingPacket | UnknownPacket

_NEW_TYPES = {PING: PingPacket, UNKNOWN: UnknownPacket}


def encode(pkt: Packet) -> bytes:
    if isinstance(pkt, PingPacket):
        return _COMMON.pack(VERSION, PING, pkt.msg_id)
    if isinstance(pkt, UnknownPacket):
        return _COMMON.pack(VERSION, UNKNOWN, pkt.msg_id)
    return base.encode(pkt)


def decode(buf: bytes) -> Packet:
    if len(buf) >= _COMMON.size:
        version, ptype, msg_id = _COMMON.unpack_from(buf)
        if version == VERSION and ptype in _NEW_TYPES:
            if len(buf) != _COMMON.size:
                raise ProtocolError(f"{_NEW_TYPES[ptype].__name__} carries no body")
            return _NEW_TYPES[ptype](msg_id)
    return base.decode(buf)

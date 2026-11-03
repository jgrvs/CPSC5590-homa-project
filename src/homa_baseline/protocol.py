"""Mini-Homa wire format.

Every packet starts with a 6-byte common header (version, type, message id). The message id is a
per-sender counter; receivers identify a message by (source address, message id). All integers
are big-endian. The network priority rides in the IP DSCP field, not in these headers.

    DATA    total_len u32, offset u32, unsched_limit u32, payload
    GRANT   offset u32 (sender may send bytes below it), priority u8
    RESEND  offset u32, length u32, priority u8
    BUSY    (no fields)  sender has not yet sent the requested bytes
    DONE    (no fields)  receiver has the whole message
"""

import struct
from dataclasses import dataclass
from enum import IntEnum

VERSION = 1

Addr = tuple[str, int]  # (IPv4 address, UDP port), as the socket module uses it


class PacketType(IntEnum):
    DATA = 1
    GRANT = 2
    RESEND = 3
    BUSY = 4
    DONE = 5


class ProtocolError(ValueError):
    pass


_COMMON = struct.Struct("!BBI")  # version, type, msg_id
_DATA = struct.Struct("!III")  # total_len, offset, unsched_limit
_GRANT = struct.Struct("!IB")  # offset, priority
_RESEND = struct.Struct("!IIB")  # offset, length, priority

COMMON_HEADER_LEN = _COMMON.size
DATA_HEADER_LEN = _COMMON.size + _DATA.size


@dataclass(frozen=True)
class DataPacket:
    msg_id: int
    total_len: int
    offset: int
    unsched_limit: int
    payload: bytes


@dataclass(frozen=True)
class GrantPacket:
    msg_id: int
    offset: int
    priority: int


@dataclass(frozen=True)
class ResendPacket:
    msg_id: int
    offset: int
    length: int
    priority: int


@dataclass(frozen=True)
class BusyPacket:
    msg_id: int


@dataclass(frozen=True)
class DonePacket:
    msg_id: int


Packet = DataPacket | GrantPacket | ResendPacket | BusyPacket | DonePacket


def encode(pkt: Packet) -> bytes:
    if isinstance(pkt, DataPacket):
        return (
            _COMMON.pack(VERSION, PacketType.DATA, pkt.msg_id)
            + _DATA.pack(pkt.total_len, pkt.offset, pkt.unsched_limit)
            + pkt.payload
        )
    if isinstance(pkt, GrantPacket):
        return _COMMON.pack(VERSION, PacketType.GRANT, pkt.msg_id) + _GRANT.pack(
            pkt.offset, pkt.priority
        )
    if isinstance(pkt, ResendPacket):
        return _COMMON.pack(VERSION, PacketType.RESEND, pkt.msg_id) + _RESEND.pack(
            pkt.offset, pkt.length, pkt.priority
        )
    if isinstance(pkt, BusyPacket):
        return _COMMON.pack(VERSION, PacketType.BUSY, pkt.msg_id)
    if isinstance(pkt, DonePacket):
        return _COMMON.pack(VERSION, PacketType.DONE, pkt.msg_id)
    raise TypeError(f"not a packet: {pkt!r}")


def decode(buf: bytes) -> Packet:
    if len(buf) < _COMMON.size:
        raise ProtocolError("packet shorter than common header")
    version, ptype, msg_id = _COMMON.unpack_from(buf)
    if version != VERSION:
        raise ProtocolError(f"unsupported version {version}")
    body = buf[_COMMON.size :]
    try:
        if ptype == PacketType.DATA:
            if len(body) < _DATA.size:
                raise ProtocolError("truncated DATA header")
            total_len, offset, unsched_limit = _DATA.unpack_from(body)
            return DataPacket(msg_id, total_len, offset, unsched_limit, bytes(body[_DATA.size :]))
        if ptype == PacketType.GRANT:
            offset, priority = _GRANT.unpack(body)
            return GrantPacket(msg_id, offset, priority)
        if ptype == PacketType.RESEND:
            offset, length, priority = _RESEND.unpack(body)
            return ResendPacket(msg_id, offset, length, priority)
        if ptype == PacketType.BUSY:
            if body:
                raise ProtocolError("BUSY carries no body")
            return BusyPacket(msg_id)
        if ptype == PacketType.DONE:
            if body:
                raise ProtocolError("DONE carries no body")
            return DonePacket(msg_id)
    except struct.error as exc:
        raise ProtocolError(f"malformed {PacketType(ptype).name}: {exc}") from exc
    raise ProtocolError(f"unknown packet type {ptype}")

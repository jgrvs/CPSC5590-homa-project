"""homa_lite transport: the baseline Transport with homa_lite's state machines and packets.

The baseline's extension point (sender_cls, receiver_cls, config_cls) swaps in the new Sender,
Receiver and HomaConfig. Two new packet types need three more overrides, because the baseline's
socket code calls its own encode/decode and routes packets by type:

- _read_packets and _emit use homa_lite's decode/encode, which know PING and UNKNOWN;
- _dispatch sends PING to the receiver side (UNKNOWN goes to the sender, as the baseline's
  catch-all already does).

The method bodies are the baseline's, with only those calls changed.
"""

import logging

from homa_baseline import transport as base
from homa_baseline.transport import MAX_DATAGRAM

from .config import HomaConfig
from .protocol import (
    Addr,
    DataPacket,
    Packet,
    PingPacket,
    ProtocolError,
    UnknownPacket,
    decode,
    encode,
)
from .receiver import Receiver
from .sender import Sender

log = logging.getLogger(__name__)


class Transport(base.Transport):
    sender_cls = Sender
    receiver_cls = Receiver
    config_cls = HomaConfig

    def _read_packets(self, limit: int = 256) -> None:
        for _ in range(limit):
            try:
                buf, src = self.sock.recvfrom(MAX_DATAGRAM)
            except BlockingIOError:
                return
            except ConnectionResetError:
                # Windows reports ICMP port-unreachable here; nothing to do with it.
                continue
            try:
                pkt = decode(buf)  # homa_lite decode: also knows PING and UNKNOWN
            except ProtocolError as exc:
                self.stats["rx_bad_packets"] += 1
                log.debug("bad packet from %s: %s", src, exc)
                continue
            self.stats["rx_packets"] += 1
            if self._trace:
                self._trace_packet("rx", src, pkt, -1)
            self._dispatch(src, pkt)

    def _dispatch(self, src: Addr, pkt: Packet) -> None:
        if isinstance(pkt, PingPacket):
            self.stats["rx_pings"] += 1
            self.receiver.on_packet(src, pkt)
        else:
            super()._dispatch(src, pkt)
            if isinstance(pkt, UnknownPacket):
                self.stats["rx_unknowns"] += 1
            if isinstance(pkt, DataPacket) and src in self.receiver.min_rtt:
                # Expose the receiver's RTT estimate per sender in the run's statistics.
                self.stats[f"min_rtt_ms {src[0]}"] = round(self.receiver.min_rtt[src] * 1e3, 2)
            if isinstance(pkt, DataPacket):
                # Copy the fast-resend counters after every DATA packet (see the method below).
                self._export_fast_resend_stats()

    def _export_fast_resend_stats(self) -> None:
        # Copy the receiver's fast-resend counters into the run statistics.
        rx = self.receiver
        self.stats["rx_fast_resends"] = rx.fast_resends  # tier 2: data past the gap + hold
        self.stats["rx_gap_timer_resends"] = rx.gap_timer_resends  # tier 1: gap older than interval
        self.stats["rx_duplicate_bytes"] = rx.duplicate_bytes  # spurious-retransmission cost
        # Most bytes ever granted but not yet received, over all messages / over messages
        # outside SRPT's top slots (see Receiver.incoming_bytes).
        self.stats["rx_peak_incoming"] = rx.peak_incoming
        self.stats["rx_peak_incoming_outside"] = rx.peak_incoming_unserved

    def _emit(self, dest: Addr, pkt: Packet, priority: int) -> None:
        if self._trace:
            self._trace_packet("tx", dest, pkt, priority)
        buf = encode(pkt)  # homa_lite encode: also knows PING and UNKNOWN
        if self._pending_out:
            self._pending_out.append((dest, buf, priority))
            return
        if not self._try_send(dest, buf, priority):
            self._pending_out.append((dest, buf, priority))

"""Mini-Homa transport: one UDP socket, one event-loop thread, per-packet DSCP.

    t = Transport(("0.0.0.0", 9000))
    msg = t.send(("10.0.0.1", 9000), payload)   # OutMessage; msg.wait() -> True on completion
    src, data = t.recv(timeout=1.0)              # whole messages only; None on timeout
    t.close()

The loop thread owns all protocol state. Application threads hand it work through a queue and
wake it with a socketpair, and get completed messages back through another queue.
"""

import collections
import logging
import os
import queue
import select
import socket
import struct
import threading
import time
from collections import deque

from .config import HomaConfig
from .protocol import Addr, BusyPacket, DataPacket, Packet, ProtocolError, decode, encode
from .receiver import Receiver
from .sender import OutMessage, Sender

log = logging.getLogger(__name__)

SOCKET_BUFFER = 4 * 1024 * 1024
MAX_DATAGRAM = 65535


class Transport:
    # Extension point for homa_lite: a subclass swaps in its own protocol state machines by
    # overriding these, without overriding __init__ (which starts the loop thread before it
    # returns, so replacing self.sender/self.receiver afterwards would race with the loop).
    sender_cls: type[Sender] = Sender
    receiver_cls: type[Receiver] = Receiver
    config_cls: type[HomaConfig] = HomaConfig

    def __init__(
        self,
        bind: Addr = ("0.0.0.0", 0),
        config: HomaConfig | None = None,
        *,
        set_dscp: bool = True,
    ):
        self.config = config or self.config_cls()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, SOCKET_BUFFER)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SOCKET_BUFFER)
        self.sock.bind(bind)
        self.sock.setblocking(False)
        # Per-packet DSCP needs sendmsg ancillary data, which Windows lacks; fall back to plain
        # sendto there (fine for unit tests, meaningless for priority experiments).
        self._dscp = set_dscp and hasattr(self.sock, "sendmsg")

        self._wake_r, self._wake_w = socket.socketpair()
        self._wake_r.setblocking(False)
        self._commands: queue.SimpleQueue[OutMessage] = queue.SimpleQueue()
        self._inbox: queue.Queue[tuple[Addr, bytes]] = queue.Queue()
        self._pending_out: deque[tuple[Addr, bytes, int]] = deque()
        self._closing = False

        self.sender = self.sender_cls(self.config, self._emit, time.monotonic)
        self.receiver = self.receiver_cls(self.config, self._emit, time.monotonic)
        self.stats = collections.Counter()
        self.stats["socket_rcvbuf"] = self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        # Debug aid: HOMA_TRACE=<file> logs every packet in and out (monotonic ns, direction,
        # type, msg_id, offset, length, priority, peer).
        trace_path = os.environ.get("HOMA_TRACE")
        self._trace = open(trace_path, "a") if trace_path else None
        if self._trace:
            self._trace.write(f"# local {self.local_addr}\n")

        self._thread = threading.Thread(target=self._loop, name="homa-loop", daemon=True)
        self._thread.start()

    # -- application API ----------------------------------------------------------------------

    @property
    def local_addr(self) -> Addr:
        return self.sock.getsockname()

    def send(self, dest: Addr, data: bytes) -> OutMessage:
        msg = OutMessage(dest, bytes(data))
        self._commands.put(msg)
        self._wake()
        return msg

    def recv(self, timeout: float | None = None) -> tuple[Addr, bytes] | None:
        try:
            return self._inbox.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        self._closing = True
        self._wake()
        self._thread.join()
        if self._trace:
            self._trace.close()
        self.sock.close()
        self._wake_r.close()
        self._wake_w.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- event loop ---------------------------------------------------------------------------

    def _wake(self) -> None:
        try:
            self._wake_w.send(b"x")
        except OSError:
            pass

    def _loop(self) -> None:
        while not self._closing:
            timeout = self._select_timeout()
            writers = [self.sock] if self._pending_out else []
            readable, writable, _ = select.select([self.sock, self._wake_r], writers, [], timeout)
            if self._wake_r in readable:
                self._drain_wake()
            if self.sock in readable:
                self._read_packets()
            if writable:
                self._flush()
            now = time.monotonic()
            for msg in self.receiver.on_timer(now):
                self.stats["rx_dropped_messages"] += 1
                log.warning("dropped incomplete message %s from %s", msg.msg_id, msg.src)
            self.stats["tx_failed_messages"] += len(self.sender.on_timer(now))
            self.sender.pump()
            self._flush()

    def _select_timeout(self) -> float | None:
        deadlines = [d for d in (self.sender.next_deadline(), self.receiver.next_deadline()) if d]
        if not deadlines:
            return None
        return max(0.0, min(deadlines) - time.monotonic())

    def _drain_wake(self) -> None:
        try:
            while self._wake_r.recv(4096):
                pass
        except BlockingIOError:
            pass
        while True:
            try:
                msg = self._commands.get_nowait()
            except queue.Empty:
                break
            self.sender.submit(msg)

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
                pkt = decode(buf)
            except ProtocolError as exc:
                self.stats["rx_bad_packets"] += 1
                log.debug("bad packet from %s: %s", src, exc)
                continue
            self.stats["rx_packets"] += 1
            if self._trace:
                self._trace_packet("rx", src, pkt, -1)
            self._dispatch(src, pkt)

    def _dispatch(self, src: Addr, pkt: Packet) -> None:
        if isinstance(pkt, DataPacket | BusyPacket):
            done = self.receiver.on_packet(src, pkt)
            if done is not None:
                self.stats["rx_messages"] += 1
                self._inbox.put((src, done.data))
        else:
            self.sender.on_packet(src, pkt)

    # -- output -------------------------------------------------------------------------------

    def _trace_packet(self, direction: str, addr: Addr, pkt: Packet, priority: int) -> None:
        offset = getattr(pkt, "offset", 0)
        length = len(pkt.payload) if isinstance(pkt, DataPacket) else getattr(pkt, "length", 0)
        self._trace.write(
            f"{time.monotonic_ns()} {direction} {type(pkt).__name__[:-6]} {pkt.msg_id} "
            f"{offset} {length} {priority} {addr[0]}:{addr[1]}\n"
        )

    def _emit(self, dest: Addr, pkt: Packet, priority: int) -> None:
        if self._trace:
            self._trace_packet("tx", dest, pkt, priority)
        buf = encode(pkt)
        if self._pending_out:
            self._pending_out.append((dest, buf, priority))
            return
        if not self._try_send(dest, buf, priority):
            self._pending_out.append((dest, buf, priority))

    def _flush(self) -> None:
        while self._pending_out:
            dest, buf, priority = self._pending_out[0]
            if not self._try_send(dest, buf, priority):
                return
            self._pending_out.popleft()

    def _try_send(self, dest: Addr, buf: bytes, priority: int) -> bool:
        try:
            if self._dscp:
                tos = struct.pack("i", (priority & 0x7) << 5)
                self.sock.sendmsg([buf], [(socket.IPPROTO_IP, socket.IP_TOS, tos)], 0, dest)
            else:
                self.sock.sendto(buf, dest)
        except BlockingIOError:
            self.stats["tx_would_block"] += 1
            return False
        except OSError as exc:
            # e.g. ENETUNREACH; drop the packet and let the protocol's timers deal with it.
            self.stats["tx_errors"] += 1
            log.debug("send to %s failed: %s", dest, exc)
            return True
        self.stats["tx_packets"] += 1
        return True

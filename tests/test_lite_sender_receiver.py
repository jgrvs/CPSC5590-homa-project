"""homa_baseline's protocol tests, run against homa_lite to catch regressions."""

import math

import pytest

from fakes import FakeClock, FakeNet
from homa_lite.config import HomaConfig
from homa_lite.protocol import (
    BusyPacket,
    DataPacket,
    DonePacket,
    GrantPacket,
    ResendPacket,
)
from homa_lite.receiver import InMessage, Receiver
from homa_lite.sender import OutMessage, OutState, Sender

CFG = HomaConfig()
RX = ("10.0.0.1", 9000)
S1 = ("10.0.0.2", 9000)
S2 = ("10.0.0.3", 9000)
S3 = ("10.0.0.4", 9000)
S4 = ("10.0.0.5", 9000)
S5 = ("10.0.0.6", 9000)


def payload(n: int, seed: int = 0) -> bytes:
    return bytes((i * 31 + seed) & 0xFF for i in range(n))


class World:
    """A receiver plus any number of senders on one fake network."""

    def __init__(self, cfg: HomaConfig = CFG):
        self.cfg = cfg
        self.clock = FakeClock()
        self.net = FakeNet()
        self.receiver = Receiver(cfg, self.net.emitter(RX), self.clock)
        self.net.attach(RX, self.receiver)
        self.senders: dict = {}
        self.delivered: list[InMessage] = []
        self.dropped: list[InMessage] = []

    def sender(self, addr) -> Sender:
        if addr not in self.senders:
            s = Sender(self.cfg, self.net.emitter(addr), self.clock)
            self.net.attach(addr, s)
            self.senders[addr] = s
        return self.senders[addr]

    def send(self, addr, data: bytes) -> OutMessage:
        msg = OutMessage(RX, data)
        self.sender(addr).submit(msg)
        return msg

    def step(self) -> None:
        """Let every sender send what it may, then deliver everything in flight."""
        for s in self.senders.values():
            s.pump()
        for _, _, result in self.net.deliver():
            if isinstance(result, InMessage):
                self.delivered.append(result)

    def run(self, rounds: int = 50) -> None:
        for _ in range(rounds):
            before = len(self.net.log)
            self.step()
            if len(self.net.log) == before and not self.net.queue:
                return

    def tick(self, seconds: float) -> None:
        self.clock.advance(seconds)
        now = self.clock()
        self.dropped.extend(self.receiver.on_timer(now))
        for s in self.senders.values():
            s.on_timer(now)


# -- basic delivery ---------------------------------------------------------------------------


def test_single_packet_message():
    w = World()
    data = payload(300)
    msg = w.send(S1, data)
    w.run()
    assert [m.data for m in w.delivered] == [data]
    assert msg.state is OutState.COMPLETED
    assert w.net.sent(GrantPacket) == []
    assert w.net.sent(DonePacket) == [DonePacket(1)]
    # Short message, top priority.
    assert w.net.log[0][3] == 7


def test_multi_packet_message_uses_grants():
    w = World()
    data = payload(50_000)
    msg = w.send(S1, data)
    w.run()
    assert msg.state is OutState.COMPLETED
    assert w.delivered[0].data == data
    assert w.net.sent(GrantPacket), "a 50 KB message must be granted"
    # The whole message went out once; no retransmissions on a lossless network.
    data_pkts = w.net.sent(DataPacket)
    assert len(data_pkts) == math.ceil(50_000 / CFG.max_payload)
    assert sorted(p.offset for p in data_pkts) == list(range(0, 50_000, CFG.max_payload))


def test_unscheduled_burst_size():
    w = World()
    w.send(S1, payload(100_000))
    w.sender(S1).pump()  # no grants yet
    pkts = w.net.sent(DataPacket)
    # Every packet whose first byte is below rtt_bytes goes out unscheduled.
    assert len(pkts) == math.ceil(CFG.rtt_bytes / CFG.max_payload)
    assert all(p.unsched_limit == CFG.rtt_bytes for p in pkts)


def test_grant_window_bounded():
    w = World()
    w.send(S1, payload(200_000))
    w.step()
    for _ in range(30):
        w.step()
        m = next(iter(w.receiver.active.values()), None)
        if m is None:
            break
        assert m.granted - m.received <= 2 * CFG.rtt_bytes


def test_empty_message_fails_immediately():
    w = World()
    msg = w.send(S1, b"")
    assert msg.state is OutState.FAILED


def test_out_of_order_arrival_reassembles():
    w = World()
    data = payload(7000)
    w.send(S1, data)
    w.sender(S1).pump()
    # Reverse the unscheduled burst before delivery.
    items = list(w.net.queue)
    w.net.queue.clear()
    w.net.queue.extend(reversed(items))
    w.run()
    assert w.delivered[0].data == data


# -- scheduling -------------------------------------------------------------------------------


def test_receiver_grants_shortest_remaining_first():
    w = World()
    w.send(S1, payload(1_000_000))
    w.send(S2, payload(30_000))
    w.step()  # unscheduled bursts arrive, receiver reacts
    # Every sender numbers its messages from 1, so grants must be keyed by destination too.
    grants = {(dest, p.msg_id): p for _, dest, p, _ in w.net.log if isinstance(p, GrantPacket)}
    by_src = {m.src: m for m in w.receiver.active.values()}
    short, long = by_src[S2], by_src[S1]
    # Two candidates, four scheduled levels: the receiver uses the two lowest levels and keeps
    # the higher ones free for a shorter message that may arrive later.
    assert short.priority == 1 and long.priority == 0
    assert grants[(S2, short.msg_id)].priority == 1
    assert grants[(S1, long.msg_id)].priority == 0


def test_single_candidate_uses_lowest_scheduled_level():
    w = World()
    w.send(S1, payload(100_000))
    w.step()
    assert w.net.sent(GrantPacket)[0].priority == 0


def test_overcommit_limits_concurrent_grants():
    # Overcommit on its own: with homa_lite's incoming budget (on by default) four windows do not
    # all fit, so it is switched off here; tests/test_lite_budget.py covers the budget.
    w = World(HomaConfig(max_incoming=0))
    for i, s in enumerate([S1, S2, S3, S4, S5]):
        w.send(s, payload(100_000 + i * 1000))
    w.step()
    granted_to = {dest for _, dest, p, _ in w.net.log if isinstance(p, GrantPacket)}
    assert len(granted_to) == CFG.overcommit
    ungranted = [m for m in w.receiver.active.values() if m.granted == m.unsched_limit]
    assert len(ungranted) == 1 and ungranted[0].src == S5  # the longest one waits


def test_one_candidate_per_sender():
    w = World()
    big = w.send(S1, payload(100_000))
    small = w.send(S1, payload(60_000))
    w.step()
    grants = w.net.sent(GrantPacket)
    # Only the shorter message is granted; the sender's SRPT would not send the other anyway.
    assert [g.msg_id for g in grants] == [small.msg_id]
    assert big.granted == CFG.rtt_bytes


def test_sender_srpt_between_its_own_messages():
    w = World()
    big = w.send(S1, payload(60_000))
    small = w.send(S1, payload(3000))
    w.sender(S1).pump()
    first_ids = [p.msg_id for p in w.net.sent(DataPacket)[:3]]
    assert first_ids == [small.msg_id] * 3  # small goes first even though big was submitted first
    assert big.sent > 0  # big's unscheduled packets followed


def test_control_packets_use_top_priority():
    w = World()
    w.send(S1, payload(50_000))
    w.run()
    for _, _, pkt, prio in w.net.log:
        if isinstance(pkt, GrantPacket | DonePacket | ResendPacket | BusyPacket):
            assert prio == CFG.control_priority


# -- loss recovery ----------------------------------------------------------------------------


def test_lost_data_packet_is_resent_after_timer():
    w = World()
    data = payload(20_000)
    dropped = []

    def drop(src, dest, pkt):
        if isinstance(pkt, DataPacket) and pkt.offset == 2800 and not dropped:
            dropped.append(pkt)
            return True
        return False

    w.net.drop = drop
    msg = w.send(S1, data)
    w.run()
    assert msg.state is OutState.SENT and not w.delivered
    assert w.net.sent(ResendPacket) == []
    w.tick(CFG.resend_interval)
    resend = w.net.sent(ResendPacket)
    assert resend == [ResendPacket(1, 2800, 1400, w.receiver.active[(S1, 1)].priority)]
    w.run()
    assert w.delivered[0].data == data and msg.state is OutState.COMPLETED
    retransmits = [x for x in w.net.log if isinstance(x[2], DataPacket) and x[2].offset == 2800]
    assert retransmits[-1][3] == CFG.resend_priority


def test_lost_tail_packet_is_resent():
    w = World()
    data = payload(5000)
    w.net.drop = lambda s, d, p: isinstance(p, DataPacket) and p.offset == 4200 and p.msg_id == 1
    w.send(S1, data)
    w.run()
    w.tick(CFG.resend_interval)
    # The RESEND carries the message's current priority (unscheduled tier for 5000 bytes).
    assert w.net.sent(ResendPacket) == [ResendPacket(1, 4200, 800, 6)]
    w.net.drop = lambda s, d, p: False
    w.run()
    assert w.delivered[0].data == data


def test_lost_grant_recovered_by_resend():
    w = World()
    data = payload(40_000)
    w.net.drop = lambda s, d, p: isinstance(p, GrantPacket)
    msg = w.send(S1, data)
    w.run()
    m = w.receiver.active[(S1, 1)]
    assert m.received == math.ceil(CFG.rtt_bytes / CFG.max_payload) * CFG.max_payload
    assert msg.granted == CFG.rtt_bytes  # sender never saw the grant
    w.tick(CFG.resend_interval)
    resends = w.net.sent(ResendPacket)
    assert len(resends) == 1 and resends[0].offset + resends[0].length == m.granted
    w.run()  # the RESEND acts as a grant; sender continues
    assert msg.granted == resends[0].offset + resends[0].length > CFG.rtt_bytes
    # Keep dropping grants; every resend interval moves the message along until it completes.
    for _ in range(20):
        if msg.state is OutState.COMPLETED:
            break
        w.tick(CFG.resend_interval)
        w.run()
    assert msg.state is OutState.COMPLETED and w.delivered[0].data == data


def test_resend_for_unsent_range_gets_busy():
    w = World()
    w.send(S1, payload(40_000))
    w.sender(S1).pump()
    w.net.deliver()
    m = w.receiver.active[(S1, 1)]
    # Pretend the receiver's RESEND asked for bytes the sender has not sent yet.
    w.sender(S1).on_packet(RX, ResendPacket(1, m.granted - 1400, 1400, 1))
    assert w.net.sent(BusyPacket) == [BusyPacket(1)]


def test_busy_resets_receiver_timers():
    w = World()
    w.send(S1, payload(40_000))
    w.step()
    m = w.receiver.active[(S1, 1)]
    w.clock.advance(CFG.receiver_timeout * 0.9)
    w.receiver.on_packet(S1, BusyPacket(1))
    assert m.last_activity == w.clock()
    w.tick(CFG.receiver_timeout * 0.9)
    assert (S1, 1) in w.receiver.active


def test_duplicate_data_counted_once():
    w = World()
    data = payload(3000)
    w.send(S1, data)
    w.sender(S1).pump()
    items = list(w.net.queue)
    w.net.queue.extend(items)  # every packet twice
    w.run()
    assert len(w.delivered) == 1 and w.delivered[0].data == data
    # The duplicates that arrived after completion were answered with DONE, not re-delivered.
    assert len(w.net.sent(DonePacket)) >= 2


# -- timeouts ---------------------------------------------------------------------------------


def test_receiver_drops_incomplete_message_after_silence():
    w = World()
    w.net.drop = lambda s, d, p: isinstance(p, DataPacket) and p.offset > 0
    w.send(S1, payload(5000))
    w.run()
    assert (S1, 1) in w.receiver.active
    w.net.drop = lambda s, d, p: True  # sender's retransmissions never arrive
    elapsed = 0.0
    while elapsed < CFG.receiver_timeout:
        w.tick(CFG.resend_interval)
        w.run()
        elapsed += CFG.resend_interval
    w.tick(CFG.resend_interval)
    assert (S1, 1) not in w.receiver.active
    assert w.net.sent(ResendPacket), "it kept asking before giving up"


def test_message_waiting_for_a_grant_slot_is_not_dropped():
    """A message starved of grants by its own sender's shorter message must survive the
    receiver timeout: its silence is the receiver's doing. (The first version dropped these.)"""
    w = World()
    big = w.send(S1, payload(300_000))
    w.step()  # big is the only candidate: granted and progressing
    small = w.send(S1, payload(120_000))
    w.step()  # small is now S1's candidate; big has all its granted bytes and waits
    key_big, key_small = (S1, big.msg_id), (S1, small.msg_id)
    assert w.receiver.active[key_big].received >= w.receiver.active[key_big].granted
    # Small's data stops arriving, so it is genuinely silent; big just waits for a slot.
    w.net.drop = lambda s, d, p: isinstance(p, DataPacket) and p.msg_id == small.msg_id
    for _ in range(int(2 * CFG.receiver_timeout / CFG.resend_interval)):
        w.tick(CFG.resend_interval)
        w.step()
    assert [m.key for m in w.dropped] == [key_small]
    assert big.state is not OutState.FAILED
    # Once small is gone, big is granted again and finishes.
    w.net.drop = lambda s, d, p: False
    for _ in range(60):
        w.step()
        if big.state is OutState.COMPLETED:
            break
    assert big.state is OutState.COMPLETED and w.delivered[-1].total_len == 300_000


def test_sender_fails_when_receiver_silent():
    w = World()
    # homa_lite answers PINGs, so "silent" means nothing at all gets back from the receiver.
    w.net.drop = lambda s, d, p: s == RX
    msg = w.send(S1, payload(100))
    w.run()
    assert msg.state is OutState.SENT
    w.tick(CFG.sender_timeout)
    assert msg.state is OutState.FAILED and msg.error
    assert msg.wait(0) is False


def test_sender_timeout_resets_on_receiver_activity():
    w = World()
    msg = w.send(S1, payload(200_000))
    w.step()
    w.tick(CFG.sender_timeout * 0.8)
    w.step()  # grants keep arriving
    w.tick(CFG.sender_timeout * 0.8)
    assert msg.state is not OutState.FAILED


def test_next_deadlines():
    w = World()
    assert w.receiver.next_deadline() is None and w.sender(S1).next_deadline() is None
    w.send(S1, payload(50_000))
    w.step()
    assert w.receiver.next_deadline() == pytest.approx(w.clock() + CFG.resend_interval)
    # homa_lite: the sender's next deadline is its first PING, not the failure timeout.
    assert w.sender(S1).next_deadline() == pytest.approx(w.clock() + CFG.ping_interval)


# -- InMessage bookkeeping --------------------------------------------------------------------


def test_inmessage_ranges_and_gaps():
    m = InMessage(S1, 1, 10_000, 10_000, 0.0)
    assert m.add(0, b"a" * 1400) == 1400
    assert m.add(2800, b"b" * 1400) == 1400
    assert m.gaps(10_000) == [(1400, 2800), (4200, 10_000)]
    assert m.add(1400, b"c" * 1400) == 1400
    assert m.ranges == [(0, 4200)]
    assert m.add(1400, b"c" * 1400) == 0  # duplicate
    assert m.add(4000, b"d" * 1400) == 1200  # partial overlap
    assert m.received == 5400 and m.gaps(10_000) == [(5400, 10_000)]
    assert m.gaps(3000) == []

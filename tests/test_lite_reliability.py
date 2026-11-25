"""homa_lite reliability: PING / UNKNOWN.

Each test reproduces one way the baseline loses or misreports a message (seen in the 1% loss
runs) and checks that homa_lite recovers. `World` is the same fake clock + fake network harness
the protocol tests use.
"""

from test_lite_sender_receiver import CFG, RX, S1, S2, World, payload

from homa_lite.protocol import (
    DataPacket,
    DonePacket,
    GrantPacket,
    PingPacket,
    UnknownPacket,
)
from homa_lite.sender import OutState


def drop_first(ptype, **match):
    """A drop rule that loses the first packet of `ptype` whose fields equal `match`."""
    state = {"dropped": False}

    def rule(src, dest, pkt):
        if state["dropped"] or not isinstance(pkt, ptype):
            return False
        if any(getattr(pkt, k) != v for k, v in match.items()):
            return False
        state["dropped"] = True
        return True

    return rule


def advance(w: World, seconds: float, step: float = 0.05) -> None:
    """Move time forward in small steps, running timers and delivering packets at each one."""
    t = 0.0
    while t < seconds - 1e-9:
        w.tick(step)
        w.run()
        t += step


# -- lost DONE --------------------------------------------------------------------------------


def test_lost_done_is_recovered_by_ping():
    w = World()
    w.net.drop = drop_first(DonePacket)
    msg = w.send(S1, payload(500))
    w.run()
    assert len(w.delivered) == 1 and msg.state is OutState.SENT  # delivered, sender unaware

    advance(w, CFG.ping_interval + 0.1)

    assert msg.state is OutState.COMPLETED
    assert len(w.net.sent(PingPacket)) == 1
    assert len(w.delivered) == 1  # the PING got DONE, not a second copy


def test_lost_done_after_long_delay_is_not_delivered_twice():
    # The DONE and the first few PING replies are all lost; the receiver must still remember the
    # message when a PING finally gets through, or it would say UNKNOWN and get a second copy.
    w = World()
    lost = {"n": 0}

    def rule(src, dest, pkt):
        if src == RX and lost["n"] < 4:
            lost["n"] += 1
            return True
        return False

    w.net.drop = rule
    msg = w.send(S1, payload(300))
    advance(w, CFG.sender_timeout - 0.5)

    assert msg.state is OutState.COMPLETED
    assert len(w.delivered) == 1
    assert not w.net.sent(UnknownPacket)


# -- message lost entirely ----------------------------------------------------------------------


def test_lost_single_packet_message_is_resent_after_unknown():
    w = World()
    w.net.drop = drop_first(DataPacket)
    msg = w.send(S1, payload(100))
    w.run()
    assert not w.delivered and msg.state is OutState.SENT

    advance(w, CFG.ping_interval + 0.1)

    assert len(w.net.sent(UnknownPacket)) == 1
    assert msg.state is OutState.COMPLETED
    assert len(w.delivered) == 1 and w.delivered[0].data == payload(100)


def test_lost_unscheduled_burst_of_large_message_is_resent():
    # Every unscheduled packet of a multi-packet message is lost, so the receiver never hears of
    # it. After UNKNOWN the sender resends that part and the receiver grants the rest normally.
    w = World()
    n_unsched = -(-CFG.rtt_bytes // CFG.max_payload)
    lost = {"n": 0}

    def rule(src, dest, pkt):
        if isinstance(pkt, DataPacket) and lost["n"] < n_unsched:
            lost["n"] += 1
            return True
        return False

    w.net.drop = rule
    data = payload(60_000, seed=3)
    msg = w.send(S1, data)
    advance(w, CFG.ping_interval + 0.5)

    assert msg.state is OutState.COMPLETED
    assert len(w.delivered) == 1 and w.delivered[0].data == data


def test_stale_unknown_does_not_resend_the_whole_message():
    # The PING travels at the top priority and can overtake the message's own unscheduled
    # packets still queued in a lower band. The receiver has no state yet and answers UNKNOWN.
    # The sender must resend only the unscheduled part, not reset and resend everything.
    w = World()
    s = w.sender(S1)
    msg = w.send(S1, payload(60_000))
    s.pump()  # the unscheduled packets leave the sender...
    queued = list(w.net.queue)
    w.net.queue.clear()  # ...and wait in a low-priority band
    w.clock.advance(CFG.ping_interval + 0.01)
    s.on_timer(w.clock())  # PING
    w.net.deliver()  # PING overtakes them: no state at the receiver -> UNKNOWN
    assert len(w.net.sent(UnknownPacket)) == 1
    assert msg.sent > 0  # nothing reset
    w.net.queue.extend(queued)  # the original packets finally arrive
    w.run()

    assert msg.state is OutState.COMPLETED and len(w.delivered) == 1
    packets = -(-msg.total_len // CFG.max_payload)
    unscheduled = -(-msg.unsched_limit // CFG.max_payload)
    # Each packet once, plus at most one extra copy of the unscheduled part.
    assert len(w.net.sent(DataPacket)) <= packets + unscheduled


# -- message waiting for a grant --------------------------------------------------------------


def test_starved_message_does_not_fail_while_receiver_is_alive():
    # The receiver has the message's unscheduled bytes but does not grant the rest for longer
    # than sender_timeout, as happens to the largest message when shorter ones keep arriving
    # (SRPT). The fake network delivers instantly, so model "busy granting others" directly by
    # switching the grant scheduler off. The baseline fails the message at sender_timeout; in
    # homa_lite the receiver answers the sender's PINGs.
    w = World()
    big = w.send(S1, payload(400_000))
    w.step()
    assert (S1, big.msg_id) in w.receiver.active
    w.receiver._schedule_grants = lambda: None

    advance(w, CFG.sender_timeout * 2)

    assert big.state is not OutState.FAILED
    assert w.net.sent(PingPacket)
    assert not w.net.sent(UnknownPacket)


def test_ping_for_message_waiting_on_grants_gets_keepalive_grant():
    # S1 has two messages; the receiver grants only S1's shorter one, so the longer one waits.
    w = World()
    big = w.send(S1, payload(200_000))
    w.send(S1, payload(50_000, seed=1))
    w.step()
    w.net.clear_log()

    w.receiver.on_packet(S1, PingPacket(big.msg_id))

    sent = [pkt for _, _, pkt, _ in w.net.log]
    assert len(sent) == 1 and isinstance(sent[0], GrantPacket)
    assert sent[0].offset == w.receiver.active[(S1, big.msg_id)].granted


# -- the cases that must not change -------------------------------------------------------------


def test_no_pings_when_nothing_is_lost():
    w = World()
    for i in range(5):
        w.send(S1, payload(800 + i))
        w.send(S2, payload(20_000 + i))
    advance(w, 1.0)
    assert len(w.delivered) == 10
    assert not w.net.sent(PingPacket)


def test_sender_still_fails_when_receiver_unreachable():
    w = World()
    w.net.drop = lambda src, dest, pkt: dest == RX  # nothing reaches the receiver
    msg = w.send(S1, payload(100))
    advance(w, CFG.sender_timeout + 0.1)
    assert msg.state is OutState.FAILED
    # Roughly one PING per ping_interval until it gives up (timers run in 50 ms steps here).
    assert len(w.net.sent(PingPacket)) >= 10


def test_tombstone_outlives_sender_pinging():
    assert CFG.tombstone_lifetime > CFG.sender_timeout + CFG.ping_interval

"""homa_lite starvation guard: a share of grants for the oldest message SRPT is not serving."""

from test_lite_sender_receiver import RX, S1, S2, S3, S4, S5, World, payload

from homa_lite.config import HomaConfig
from homa_lite.protocol import GrantPacket

CFG = HomaConfig()


def starve_big(cfg: HomaConfig) -> tuple[World, object, int, int]:
    """S1 sends a large message first, then four shorter ones arrive from other senders.

    The four fill all `overcommit` SRPT slots and each has less left than the large one, so pure
    SRPT stops granting the large message until one of them no longer needs grants. Runs for
    as long as SRPT leaves the large message out. Returns the world, the large message, and what
    the receiver had granted it when SRPT moved on and when SRPT came back to it.
    """
    w = World(cfg)
    big = w.send(S1, payload(1_000_000))
    w.step()  # big's unscheduled bytes arrive first, so it is the oldest message
    w.clock.advance(0.001)
    others = [w.send(s, payload(150_000, seed=i)) for i, s in enumerate((S2, S3, S4, S5))]
    w.step()
    key = (S1, big.msg_id)
    assert key in w.receiver.active

    def srpt_serves_big() -> bool:
        return key in {m.key for m in w.receiver._candidates()[: cfg.overcommit]}

    assert not srpt_serves_big()  # SRPT has moved on to the shorter messages
    granted_then = granted_last = w.receiver.active[key].granted
    steps = 0
    while not srpt_serves_big():
        granted_last = w.receiver.active[key].granted
        w.step()
        steps += 1
        assert steps < 500
    assert not any(o.finished for o in others)
    return w, big, granted_then, granted_last


def grants_to(w: World, msg_id: int) -> list[GrantPacket]:
    return [
        p
        for src, dest, p, _ in w.net.log
        if src == RX and dest == S1 and isinstance(p, GrantPacket) and p.msg_id == msg_id
    ]


def test_oldest_message_gets_grants_while_srpt_serves_shorter_ones():
    w, big, granted_then, granted_last = starve_big(CFG)
    assert w.receiver.fifo_granted_total >= 2 * CFG.fifo_grant_increment
    assert granted_last > granted_then
    fifo = [g for g in grants_to(w, big.msg_id) if g.priority == CFG.max_scheduled_priority]
    assert fifo, "expected grants at the top scheduled priority for the starving message"


def test_guard_off_is_pure_srpt():
    w, big, granted_then, granted_last = starve_big(HomaConfig(fifo_grant_fraction=0))
    assert w.receiver.fifo_granted_total == 0
    # Pure SRPT: not one more byte for the large message while the shorter ones last.
    assert granted_last == granted_then


def test_guard_takes_about_its_share():
    w, _, _, _ = starve_big(CFG)
    rx = w.receiver
    f = CFG.fifo_grant_fraction
    share = rx.fifo_granted_total / (rx.fifo_granted_total + rx.srpt_granted_total)
    assert 0 < share <= f + 0.02


def test_no_fifo_grants_when_srpt_serves_everyone():
    w = World(CFG)
    w.send(S1, payload(300_000))
    w.send(S2, payload(200_000))
    w.run(500)
    assert len(w.delivered) == 2
    assert w.receiver.fifo_granted_total == 0


def test_large_message_still_completes_and_window_stays_bounded():
    w, big, _, _ = starve_big(CFG)
    for _ in range(500):
        if big.finished:
            break
        w.step()
        for m in w.receiver.active.values():
            assert m.granted - m.received <= 2 * CFG.rtt_bytes
    assert big.finished and w.delivered[-1].data == payload(1_000_000)

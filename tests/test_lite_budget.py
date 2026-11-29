"""homa_lite incoming budget (max_incoming): a limit on granted-but-not-received bytes in total.

The fake network delivers everything at once, so after each World.step() every unscheduled
byte has arrived and what is still pending is granted data only, which the budget limits.
"""

from test_lite_sender_receiver import S1, S2, S3, S4, S5, World, payload

from homa_lite.config import HomaConfig

S6, S7, S8 = ("10.0.0.7", 9000), ("10.0.0.8", 9000), ("10.0.0.9", 9000)
EIGHT = (S1, S2, S3, S4, S5, S6, S7, S8)
RTT = 0.100


def incast(cfg: HomaConfig, size: int = 300_000) -> World:
    w = World(cfg)
    for i, s in enumerate(EIGHT):
        w.send(s, payload(size + 1_000 * i, seed=i))  # distinct sizes: a fixed SRPT order
    return w


def pending(w: World, src) -> int:
    m = next(m for m in w.receiver.active.values() if m.src == src)
    return max(0, m.granted - m.received)


def test_on_by_default_and_a_limit_that_never_binds_changes_nothing():
    assert HomaConfig().max_incoming > 0  # chosen by experiment, see config.py

    def packets(cfg):
        w = incast(cfg)
        for _ in range(40):
            w.step()
        return [(src, dest, pkt) for src, dest, pkt, _ in w.net.log]

    assert packets(HomaConfig(max_incoming=0)) == packets(HomaConfig(max_incoming=10**9))


def test_total_never_exceeds_the_budget():
    cfg = HomaConfig(max_incoming=40_000)
    w = incast(cfg)
    peak = 0
    for _ in range(200):
        w.step()
        total = w.receiver.incoming_total()
        assert total <= cfg.max_incoming
        peak = max(peak, total)
    assert peak > 30_000  # the budget is used, not just respected
    # Without the budget the same incast keeps more in flight.
    w = incast(HomaConfig(max_incoming=0))
    w.step()
    assert w.receiver.incoming_total() > cfg.max_incoming


def test_shortest_message_is_granted_first():
    # A budget only just above the floor (top window 20 KB + rtt_bytes): the shortest message
    # takes its window, the longest gets nothing yet.
    w = incast(HomaConfig(max_incoming=30_000))
    w.step()
    assert pending(w, S1) > 0
    assert pending(w, S8) == 0


def test_messages_still_finish():
    w = incast(HomaConfig(max_incoming=40_000), size=60_000)
    w.run(rounds=500)
    assert len(w.delivered) == len(EIGHT)


def test_long_path_keeps_the_top_window():
    # 100 ms RTT: the top message's window is one BDP (125 KB) + rtt_bytes. A 40 KB budget must
    # not cut it, or the link could not be filled (the floor in _incoming_limit).
    cfg = HomaConfig(max_incoming=40_000)
    w = World(cfg)
    big = w.send(S1, payload(2_000_000))
    for _ in range(4):
        w.step()
        w.clock.advance(RTT)
    m = w.receiver.active[(S1, big.msg_id)]
    assert m.granted - m.received > 2 * cfg.rtt_bytes


def test_starvation_guard_obeys_the_budget_and_still_grants():
    # A large share for the guard so it acts often; the budget must hold anyway.
    cfg = HomaConfig(max_incoming=40_000, fifo_grant_fraction=0.5)
    w = incast(cfg)
    for _ in range(200):
        w.step()
        assert w.receiver.incoming_total() <= cfg.max_incoming
    assert w.receiver.fifo_granted_total > 0

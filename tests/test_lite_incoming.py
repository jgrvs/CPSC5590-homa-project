"""homa_lite incoming-bytes measurement: granted (or unscheduled) bytes not yet received.

Only a measurement: it must not change what the receiver grants.
"""

from test_lite_sender_receiver import S1, S2, S3, S4, S5, World, payload

from homa_lite.config import HomaConfig

CFG = HomaConfig()


def pending(w: World) -> dict:
    return {m.key: max(0, m.granted - m.received) for m in w.receiver.active.values()}


def test_total_is_the_sum_over_all_active_messages():
    w = World(CFG)
    for i, s in enumerate((S1, S2, S3, S4, S5)):
        w.send(s, payload(200_000, seed=i))
    w.step()
    total, _ = w.receiver.incoming_bytes()
    assert total == sum(pending(w).values())
    # Four messages hold granted bytes (overcommit), each at most its 2 * rtt_bytes window; the
    # fifth has only its unscheduled bytes, all received.
    assert sum(1 for p in pending(w).values() if p > 0) == CFG.overcommit
    assert total <= CFG.overcommit * 2 * CFG.rtt_bytes


def test_peak_and_trace_follow_the_total():
    w = World(CFG)
    for i, s in enumerate((S1, S2, S3, S4, S5)):
        w.send(s, payload(200_000, seed=i))
    for _ in range(5):
        w.step()
    rx = w.receiver
    assert rx.peak_incoming == max(total for _, total, _ in rx.incoming_trace)
    assert rx.incoming_trace[-1][1:] == rx.incoming_bytes()
    # Consecutive entries differ: the trace only records changes.
    assert all(
        a[1:] != b[1:] for a, b in zip(rx.incoming_trace, rx.incoming_trace[1:], strict=False)
    )


def test_outside_counts_messages_pushed_out_of_the_top_slots():
    # S1's long message is granted first; four shorter messages then take all four SRPT slots.
    # The bytes S1 was already granted are still on their way: they count as outside the top.
    w = World(CFG)
    w.send(S1, payload(900_000, seed=1))
    w.step()  # S1's unscheduled data arrives; it gets a grant
    s1_key = next(iter(w.receiver.active))
    granted_before = w.receiver.active[s1_key].granted
    for i, s in enumerate((S2, S3, S4, S5)):
        w.send(s, payload(100_000, seed=10 + i))
    w.step()
    rx = w.receiver
    top = {m.key for m in rx._candidates()[: CFG.overcommit]}
    assert s1_key not in top
    total, outside = rx.incoming_bytes()
    assert outside == pending(w)[s1_key]
    assert rx.active[s1_key].granted >= granted_before
    assert rx.peak_incoming_unserved >= outside


def test_recording_has_no_side_effects(monkeypatch):
    # The same workload with the recording switched off sends exactly the same packets.
    def packets():
        w = World(CFG)
        for i, s in enumerate((S1, S2, S3, S4, S5)):
            w.send(s, payload(150_000, seed=i))
        for _ in range(30):
            w.step()
        return [(src, dest, pkt) for src, dest, pkt, _ in w.net.log]

    with_recording = packets()
    monkeypatch.setattr("homa_lite.receiver.Receiver._record_incoming", lambda self: None)
    assert packets() == with_recording


def test_never_negative_when_a_message_gets_a_whole_last_packet():
    # A sender sends whole packets, so a message can receive a little more than it was granted.
    # That leaves nothing in flight; it must not make the total smaller.
    w = World(CFG)
    for i, s in enumerate((S1, S2, S3, S4, S5)):
        w.send(s, payload(300_000, seed=i))
    over_granted = False
    for _ in range(400):
        w.step()
        w.clock.advance(0.004)
        rx = w.receiver
        over_granted |= any(m.received > m.granted for m in rx.active.values())
        total, outside = rx.incoming_bytes()
        assert total >= 0 and outside >= 0
        assert total == sum(pending(w).values())
    assert over_granted  # the case this test is about did occur

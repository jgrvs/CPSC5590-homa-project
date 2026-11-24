from homa_baseline.config import HomaConfig


def test_priority_layout():
    cfg = HomaConfig()
    assert cfg.max_priority == 7
    assert cfg.max_scheduled_priority == 3


def test_unscheduled_priority_tiers():
    cfg = HomaConfig()
    assert cfg.unscheduled_priority(1) == 7
    assert cfg.unscheduled_priority(1400) == 7
    assert cfg.unscheduled_priority(1401) == 6
    assert cfg.unscheduled_priority(5600) == 6
    assert cfg.unscheduled_priority(5601) == 5
    assert cfg.unscheduled_priority(15_000) == 5
    assert cfg.unscheduled_priority(15_001) == 4
    assert cfg.unscheduled_priority(10**6) == 4


def test_unscheduled_limit_is_capped_by_message_length():
    cfg = HomaConfig(rtt_bytes=10_000)
    assert cfg.unscheduled_limit(500) == 500
    assert cfg.unscheduled_limit(50_000) == 10_000

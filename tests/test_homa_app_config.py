from homa_app import load_config


def test_tuple_override():
    cfg = load_config("homa_baseline", "unsched_cutoffs=3140:15433:126733")
    assert cfg.unsched_cutoffs == (3140, 15433, 126733)


def test_empty_tuple_override():
    assert load_config("homa_baseline", "unsched_cutoffs=").unsched_cutoffs == ()


def test_float_override():
    cfg = load_config("homa_baseline", "rtt_bytes=5000,resend_interval=0.1")
    assert cfg.rtt_bytes == 5000
    assert cfg.resend_interval == 0.1


def test_tuple_mixed_with_float_override():
    cfg = load_config(
        "homa_baseline", "unsched_cutoffs=3140:15433:126733,rtt_bytes=5000,resend_interval=0.1"
    )
    assert cfg.unsched_cutoffs == (3140, 15433, 126733)
    assert cfg.rtt_bytes == 5000
    assert cfg.resend_interval == 0.1


def test_round_trip_with_cutoffs_module():
    from cutoffs import format_override

    cfg = load_config("homa_baseline", format_override((100, 200, 300)))
    assert cfg.unsched_cutoffs == (100, 200, 300)


def test_bool_override():
    assert load_config("homa_lite", "adaptive_window=0").adaptive_window is False
    assert load_config("homa_lite", "adaptive_window=1").adaptive_window is True

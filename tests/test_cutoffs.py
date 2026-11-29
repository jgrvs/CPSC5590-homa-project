from cutoffs import apply_auto_cutoffs, format_override
from homa_app import load_config
from workload import Workload


def test_auto_cutoffs_appended_to_existing_config():
    out = apply_auto_cutoffs("rtt_bytes=5000,link_mbps=20", "homa_lite", Workload(), 4)
    cfg = load_config("homa_lite", out)
    assert cfg.rtt_bytes == 5000 and cfg.link_mbps == 20.0  # existing overrides kept
    assert len(cfg.unsched_cutoffs) == 3


def test_auto_cutoffs_default_workload():
    out = apply_auto_cutoffs("", "homa_baseline", Workload(), 4)
    assert load_config("homa_baseline", out).unsched_cutoffs == (3140, 15433, 126733)


def test_explicit_cutoffs_win():
    assert apply_auto_cutoffs("unsched_cutoffs=1:2:3", "homa_baseline", Workload(), 4) == (
        "unsched_cutoffs=1:2:3"
    )


def test_rtt_bytes_override_changes_cutoffs():
    default = apply_auto_cutoffs("", "homa_baseline", Workload(), 4)
    small = apply_auto_cutoffs("rtt_bytes=5000", "homa_baseline", Workload(), 4)
    assert default.split("unsched_cutoffs=")[1] != small.split("unsched_cutoffs=")[1]


def test_round_trip():
    assert load_config("homa_baseline", format_override((10, 20, 30))).unsched_cutoffs == (
        10,
        20,
        30,
    )

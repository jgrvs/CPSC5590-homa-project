from homa_app import load_config
from workload import Workload, schedule

from homa_baseline.config import HomaConfig


# determines the number of bytes an unscheduled message sends before getting a grant
def unscheduled_weight(size: int, rtt_bytes: int) -> int:
    if size <= 0:
        raise ValueError(f"size must be positive, got {size}")
    return min(size, rtt_bytes)


# gets all the message sizes that would be sent by `senders`
def workload_sizes(w: Workload, senders: int) -> list[int]:
    sizes = []
    for i in range(senders):
        for _t, size in schedule(w, i):
            sizes.append(size)
    return sizes


# walks through all the sizes and puts a cutoff wherever the cumulative unscheduled weight
# crosses a fraction of the total unscheduled weight
def equal_byte_cutoffs(sizes: list[int], rtt_bytes: int, levels: int) -> tuple[int, ...]:
    if levels < 1:
        raise ValueError(f"levels must be >= 1, got {levels}")
    if not sizes:
        raise ValueError("sizes must not be empty")

    total_bytes = sum(unscheduled_weight(size, rtt_bytes) for size in sizes)

    cutoffs = []
    running_bytes = 0
    next_k = 1

    for size in sorted(sizes):
        running_bytes += unscheduled_weight(size, rtt_bytes)
        while next_k < levels and running_bytes >= next_k * total_bytes / levels:
            cutoffs.append(size)
            next_k += 1

    assert len(cutoffs) == levels - 1, f"expected {levels - 1} cutoffs, got {len(cutoffs)}"
    return tuple(cutoffs)


# computes the fraction of unscheduled bytes that fall into each level defined by the cutoffs
def level_shares(sizes: list[int], cutoffs: tuple[int, ...], rtt_bytes: int) -> list[float]:
    per_level = [0] * (len(cutoffs) + 1)
    for size in sizes:
        level = sum(1 for cutoff in cutoffs if size > cutoff)
        per_level[level] += unscheduled_weight(size, rtt_bytes)

    total_bytes = sum(per_level)
    return [b / total_bytes for b in per_level]


# formats the cutoffs as a string for use in the configuration
def format_override(cutoffs: tuple[int, ...]) -> str:
    return "unsched_cutoffs=" + ":".join(str(c) for c in cutoffs)


# applies the auto-computed cutoffs to the configuration string, unless the user has already
# specified cutoffs
def apply_auto_cutoffs(config: str, transport: str, w: Workload, senders: int) -> str:
    if "unsched_cutoffs" in config:
        return config  # user already specified cutoffs, don't override
    cfg = load_config(transport, config)
    levels = len(cfg.unsched_cutoffs) + 1
    cutoffs = equal_byte_cutoffs(workload_sizes(w, senders), rtt_bytes=cfg.rtt_bytes, levels=levels)
    return ",".join(filter(None, [config, format_override(cutoffs)]))


def main():
    config = HomaConfig()
    w = Workload()
    levels = len(config.unsched_cutoffs) + 1
    sizes = workload_sizes(w, senders=4)
    computed_cutoffs = equal_byte_cutoffs(sizes, rtt_bytes=config.rtt_bytes, levels=levels)
    print(f"{len(sizes)} messages, rtt_bytes={config.rtt_bytes}, levels={levels}")
    for name, cutoffs in (("config", config.unsched_cutoffs), ("computed", computed_cutoffs)):
        shares = level_shares(sizes, cutoffs, rtt_bytes=config.rtt_bytes)
        print(f"{name}: {format_override(cutoffs)}")
        print(f"  shares: {', '.join(f'{s:.1%}' for s in shares)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

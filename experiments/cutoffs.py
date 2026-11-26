from workload import Workload, schedule
from homa_baseline.config import HomaConfig

def unscheduled_weight(size: int, rtt_bytes: int) -> int:
    if size <= 0:
        raise ValueError(f"size must be positive, got {size}")
    return min(size, rtt_bytes)


def workload_sizes(w: Workload, senders: int) -> list[int]:
    sizes = []
    for i in range(senders):
        for _t, size in schedule(w, i):
            sizes.append(size)
    return sizes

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

def level_shares(sizes: list[int], cutoffs: tuple[int, ...], rtt_bytes: int) -> list[float]:
    per_level = [0] * (len(cutoffs) + 1)
    for size in sizes:
        level = sum(1 for cutoff in cutoffs if size > cutoff)
        per_level[level] += unscheduled_weight(size, rtt_bytes)

    total_bytes = sum(per_level)
    return [b / total_bytes for b in per_level]

def format_override(cutoffs: tuple[int, ...]) -> str:
    return "unsched_cutoffs=" + ":".join(str(c) for c in cutoffs)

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

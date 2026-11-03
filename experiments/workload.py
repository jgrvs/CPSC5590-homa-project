"""Message workload shared by the Homa and TCP applications.

Each sender gets a schedule of (time offset, size) pairs derived deterministically from the
workload parameters and its index, so every transport is measured against the identical
sequence of messages. Arrivals are Poisson; sizes are log-uniform within three classes that
roughly follow datacenter traces: most messages are small, most bytes are in large ones.
"""

import argparse
import json
import math
import random
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Workload:
    seed: int = 1
    duration: float = 20.0  # seconds of message arrivals per sender
    rate: float = 10.0  # messages per second per sender
    small: tuple[int, int] = (100, 2_000)
    medium: tuple[int, int] = (2_000, 50_000)
    large: tuple[int, int] = (100_000, 1_000_000)
    mix: tuple[float, float, float] = (0.80, 0.15, 0.05)
    incast_every: float = 0.0  # every N seconds all senders fire one message at once; 0 = off
    incast_size: int = 50_000

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> "Workload":
        d = json.loads(text)
        for key in ("small", "medium", "large", "mix"):
            if key in d:
                d[key] = tuple(d[key])
        return cls(**d)


def _log_uniform(rng: random.Random, lo: int, hi: int) -> int:
    return int(round(math.exp(rng.uniform(math.log(lo), math.log(hi)))))


def schedule(w: Workload, sender_index: int) -> list[tuple[float, int]]:
    rng = random.Random(f"{w.seed}:{sender_index}")  # str seeds hash deterministically
    classes = (w.small, w.medium, w.large)
    out = []
    t = 0.0
    while True:
        t += rng.expovariate(w.rate)
        if t >= w.duration:
            break
        lo, hi = rng.choices(classes, weights=w.mix)[0]
        out.append((t, _log_uniform(rng, lo, hi)))
    if w.incast_every > 0:
        k = 1
        while k * w.incast_every < w.duration:
            out.append((k * w.incast_every, w.incast_size))
            k += 1
    out.sort()
    return out


def mean_size(w: Workload) -> float:
    means = []
    for lo, hi in (w.small, w.medium, w.large):
        means.append((hi - lo) / (math.log(hi) - math.log(lo)))  # mean of a log-uniform
    return sum(f * m for f, m in zip(w.mix, means, strict=True))


def offered_load_bps(w: Workload, senders: int) -> float:
    load = senders * w.rate * mean_size(w) * 8
    if w.incast_every > 0:
        load += senders * w.incast_size * 8 / w.incast_every
    return load


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Describe a workload's offered load")
    p.add_argument("--senders", type=int, default=4)
    p.add_argument("--rate", type=float, default=10.0)
    p.add_argument("--bottleneck-mbit", type=float, default=10.0)
    a = p.parse_args()
    w = Workload(rate=a.rate)
    load = offered_load_bps(w, a.senders)
    print(f"mean message size: {mean_size(w):,.0f} B")
    print(f"offered load: {load / 1e6:.2f} Mbit/s = {load / (a.bottleneck_mbit * 1e6):.0%}")
    for i in range(a.senders):
        s = schedule(w, i)
        print(f"sender {i}: {len(s)} messages, {sum(n for _, n in s):,} bytes")

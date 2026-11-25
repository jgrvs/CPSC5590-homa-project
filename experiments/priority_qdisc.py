"""Priority queues for the emulated switch.

Mininet's TCLink gives the bottleneck port `htb (rate) -> netem (delay, loss)`: one FIFO. Homa
assumes the switch has several priority queues and serves the highest non-empty one first, so
on the port toward the receiver we replace that chain with

    htb (rate limit)
      -> prio, 8 bands, strict priority
           -> netem per band (delay, loss, queue limit)

and u32 filters that map the DSCP class selector (TOS byte bits 7..5) to a band: DSCP CS7 is
band 0 (served first), CS0 is band 7. Frames the filters do not classify (ARP) go to band 0:
a real switch does not starve its control plane. The first version put them in the lowest
band, where ARP replies drowned under priority-0 data; the receiver's neighbor probes then
failed and the kernel black-holed one sender for about a second at a time.
"""

import re


def install_priority_qdisc(
    node,
    intf: str,
    rate_mbit: float,
    delay: str = "1ms",
    loss: float = 0.0,
    limit: int = 100,
    bands: int = 8,
) -> None:
    netem = f"netem delay {delay} limit {limit}"
    if loss:
        netem += f" loss {loss}%"
    priomap = " ".join(["0"] * 16)
    cmds = [
        f"tc qdisc del dev {intf} root",
        f"tc qdisc add dev {intf} root handle 1: htb default 1",
        f"tc class add dev {intf} parent 1: classid 1:1 htb rate {rate_mbit}mbit burst 15k",
        f"tc qdisc add dev {intf} parent 1:1 handle 10: prio bands {bands} priomap {priomap}",
    ]
    for band in range(bands):
        cmds.append(f"tc qdisc add dev {intf} parent 10:{band + 1} handle {20 + band}: {netem}")
    for level in range(bands):
        band = bands - 1 - level
        cmds.append(
            f"tc filter add dev {intf} parent 10: protocol ip prio 1 u32 "
            f"match ip dsfield {level << 5:#x} 0xe0 flowid 10:{band + 1}"
        )
    for cmd in cmds:
        out = node.cmd(cmd)
        if out.strip() and "sch_htb" not in out:
            raise RuntimeError(f"{cmd!r} failed: {out.strip()}")


_QDISC = re.compile(
    r"qdisc netem (\d+): parent 10:(\d+).*?\n\s*Sent (\d+) bytes (\d+) pkt \(dropped (\d+)"
)


_NETEM_DROPS = re.compile(r"qdisc netem \S+ .*?\n\s*Sent \d+ bytes \d+ pkt \(dropped (\d+)")


def qdisc_drops(node, intf: str) -> int:
    """Packets dropped on an interface.

    Only the netem leaves are counted: they hold the queue limit, so that is where packets are
    dropped. A parent qdisc (htb, prio) reports its children's drops again in its own counter,
    so summing every qdisc counted each drop twice on a plain TCLink (htb -> netem) and three
    times on the priority port (htb -> prio -> netem).
    """
    out = node.cmd(f"tc -s qdisc show dev {intf}")
    return sum(int(n) for n in _NETEM_DROPS.findall(out))


def band_stats(node, intf: str) -> dict[int, dict[str, int]]:
    """Per-band counters from `tc -s`, keyed by priority level (7 = served first)."""
    out = node.cmd(f"tc -s qdisc show dev {intf}")
    stats = {}
    for _, band, sent_bytes, pkts, dropped in _QDISC.findall(out):
        level = 8 - int(band)
        stats[level] = {"bytes": int(sent_bytes), "packets": int(pkts), "dropped": int(dropped)}
    return stats

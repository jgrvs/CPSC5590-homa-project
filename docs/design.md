# Mini-Homa design and specification

This document began as an AI-assisted design and written specification for the baseline
(`src/homa_baseline/`), proposed from the team's project proposal and reference sources. It also
contains later diagnostic, design, and evaluation notes developed with continued AI assistance.
See [AI assistance and student contributions](ai-use.md) for attribution and recorded decisions.
The design borrows its mechanisms from the reference user-space
implementation ([PlatformLab/Homa](https://github.com/PlatformLab/Homa), in particular
`Protocol.h`, `Sender.cc`, `Receiver.cc`, `Policy.cc`) and the Linux kernel module
([PlatformLab/HomaModule](https://github.com/PlatformLab/HomaModule)). Background: Ousterhout,
*It's Time to Replace TCP in the Datacenter* (arXiv 2210.00714) and the LWN article on the
kernel module (lwn.net/Articles/1003059).

## Goals and scope

Mini-Homa is a message-oriented transport over UDP with the four properties the proposal lists:

1. Message-based: packets carry a message id, offset and total length; the receiver delivers
   whole messages.
2. Receiver-driven flow control: a sender transmits one bandwidth-delay product of a message
   unsolicited; the receiver grants the rest, shortest remaining message first.
3. Priorities: every packet carries a DSCP priority and the emulated switch serves higher
   priorities first.
4. Receiver-driven loss recovery: the receiver notices missing data and asks for it again.

It is one-way messages, not RPCs; there is no connection, handshake or per-peer setup. Everything
runs in user space, single-threaded, in Python.

## Architecture

```mermaid
flowchart LR
    subgraph S["Sender host s1 … sN"]
        A1[Application<br/>send dest, bytes] --> T1[Transport<br/>send queue, timers] --> U1[UDP socket<br/>DSCP per packet]
    end
    subgraph SW["Switch sw1, port toward rx"]
        H[htb<br/>10 Mbit/s limit] --> P[prio<br/>8 bands by DSCP] --> N[netem<br/>delay, loss]
    end
    subgraph R["Receiver host rx"]
        U2[UDP socket<br/>one port for all] --> T2[Transport<br/>reassembly, SRPT grants] --> A2[Application<br/>recv → message]
    end
    U1 -- "DATA, priority from size" --> H
    N --> U2
    U2 -. "GRANT, RESEND, DONE at priority 7" .-> U1
```

Every host runs the same transport; sender and receiver are roles within one message. The only
contended link is the switch port toward `rx`, so that is the only link with priority queues.
Control packets travel the other way, where nothing competes with them.

### Transport

One UDP socket per host and one event-loop thread. The loop owns all protocol state; application
threads hand it work through a queue and receive completed messages through another.

```python
t = Transport(("0.0.0.0", 9000))
msg = t.send(("10.0.0.1", 9000), payload)  # OutMessage; msg.wait(timeout) -> True on completion
src, data = t.recv(timeout=1.0)  # whole messages only; None on timeout
t.close()
```

An improved implementation extends the baseline by subclassing `Transport` and overriding its
`sender_cls`, `receiver_cls` and `config_cls` class attributes; the baseline files stay frozen.

`Sender` and `Receiver` are pure state machines. They receive packets and the time from the
transport and emit packets through a callback, so unit tests drive them with a fake clock and a
fake lossy network with no sockets or root.

The DSCP byte is set per packet with `sendmsg` ancillary data (`IP_TOS`), so one socket serves all
priorities. Priority level *p* (0–7) maps to DSCP class selector CS*p*, i.e. TOS byte `p << 5`.

## Wire format

Every packet starts with a 6-byte common header: `version` u8, `type` u8, `msg_id` u32. The
message id is a per-sender counter; the receiver identifies a message by
`(source IP, source port, msg_id)`. Integers are big-endian.

| Type | Extra fields | Sent by | Meaning |
|---|---|---|---|
| `DATA` | `total_len` u32, `offset` u32, `unsched_limit` u32, payload ≤ 1400 B | sender | one segment of a message |
| `GRANT` | `offset` u32, `priority` u8 | receiver | sender may transmit packets starting below `offset`, at `priority` |
| `RESEND` | `offset` u32, `length` u32, `priority` u8 | receiver | retransmit this byte range; also acts as a grant up to its end |
| `BUSY` | none | sender | reply to a `RESEND` for bytes not sent yet: still alive, wait |
| `DONE` | none | receiver | whole message received; sender frees its state |

Offsets are in bytes (the kernel module's convention) rather than packet indexes (the user-space
library's), so grants and gaps use one unit.

## Sender rules

- `send()` assigns the next `msg_id`, sets `unsched_limit = min(len, rtt_bytes)`, and picks the
  unscheduled priority from the message length. `granted` starts at `unsched_limit`.
- The send loop is SRPT across the sender's own messages: among messages with
  `granted > sent`, send one packet of the one with the fewest bytes remaining, repeat. A packet
  may be sent if its first byte is below `granted`, so a grant that ends mid-packet releases the
  whole packet.
- `GRANT`: `granted = max(granted, offset)`; later packets use the grant's priority.
- `RESEND`: if the range reaches past `granted`, extend `granted` (a `GRANT` was lost).
  Retransmit the already-sent packets in the range at the resend priority. If none of the range
  has been sent, reply `BUSY`.
- `DONE`: complete; the application's `wait()` returns.
- No packet from the receiver for `sender_timeout` while a message is unfinished → it fails with
  an error the application can read.

## Receiver rules

- The first `DATA` of an unknown id creates the message from `total_len` and `unsched_limit`.
  Segments are stored by offset in a sorted range list; duplicates count once. When every byte is
  present the message is delivered, `DONE` is sent, and the state is replaced by a tombstone for
  `receiver_timeout` so a late duplicate gets another `DONE` instead of fresh state.
- Grant scheduler, run after every `DATA` and whenever a message completes or is dropped:
  - A message is *scheduled* while `total_len > unsched_limit` and `granted < total_len`.
  - For each sender, the scheduled message with the fewest remaining bytes is that sender's
    candidate. Granting two messages from one sender is pointless because the sender does SRPT
    itself.
  - Candidates are ranked by remaining bytes. The top `overcommit` get scheduled priorities by
    rank; the rest wait. When there are fewer candidates than scheduled levels the lowest levels
    are used, so a shorter message arriving later can be slotted above without regranting
    (`priority = max_scheduled − slot − unused`, as in `Receiver.cc`).
  - A candidate gets a `GRANT` when `granted − received < rtt_bytes`, raising `granted` to
    `min(received + 2·rtt_bytes, total_len)`. Between one and two windows are always outstanding.
- Resend timer per message, reset by every `DATA` or `BUSY` from its sender. On expiry, if
  `granted > received`, send one `RESEND` per missing range below `min(granted, total_len)`,
  carrying the message's current priority. A message whose granted bytes have all arrived is
  waiting on the receiver, not the sender, and gets no `RESEND` (same rule as the kernel module).
- No `DATA` or `BUSY` for `receiver_timeout` → drop the message.

Why a `RESEND` doubles as a grant: the missing range may be missing because the sender never
got the `GRANT`. Either way the receiver wants those bytes; the sender retransmits what it sent and
treats the rest as newly granted.

## Priorities

| Level | Used for |
|---|---|
| 7 | messages ≤ 1 packet; all control packets; all retransmissions |
| 6 | unscheduled part of messages ≤ 4 packets (5600 B) |
| 5 | unscheduled part of messages ≤ 15 KB |
| 4 | unscheduled part of larger messages |
| 3 → 0 | scheduled bytes, by SRPT rank (shortest remaining = 3) |

The layout mirrors `Policy.cc`: unscheduled tiers above every scheduled tier, with cutoffs scaled
to our packet size instead of the paper's workload.

## Message lifecycle

```mermaid
sequenceDiagram
    participant S as Sender s1
    participant R as Receiver rx
    S->>R: DATA ×k, first rtt_bytes unscheduled, priority from size
    R-->>S: GRANT offset + priority (SRPT slot)
    S->>R: DATA, scheduled bytes at granted priority
    S-xR: DATA dropped at the bottleneck
    Note over R: resend timer fires
    R-->>S: RESEND offset, length, priority
    S->>R: DATA retransmission at priority 7
    R-->>S: DONE
```

## Switch priority queues

`experiments/priority_qdisc.py` replaces Mininet's `htb → netem` chain on the switch port toward
`rx` with `htb (rate) → prio (8 bands, strict) → netem (delay, loss, limit) per band`, plus u32
filters mapping the DSCP class selector to a band. This was verified before implementation:
packets sent from Python with per-packet TOS landed in the expected bands, and the kernel raised
no work-conserving warnings.

Frames the filters do not classify (ARP) go to the top band. The first version sent them to the
bottom band, where ARP replies were lost under priority-0 data; the receiver's neighbor probes then
failed and the kernel black-holed one sender for about a second at a time, which looked exactly like
protocol loss. The runner also installs static ARP entries so neighbor resolution never enters the
measurements.

## Parameters (`HomaConfig`)

| Parameter | Default | Notes |
|---|---|---|
| `max_payload` | 1400 B | 18 B Homa + 8 B UDP + 20 B IP = 1446 ≤ 1500 MTU |
| `rtt_bytes` | 10 000 B | one BDP in Homa; our topology's BDP is ≈ 5 KB, so this is generous |
| `overcommit` | 4 | senders granted concurrently |
| `unsched_cutoffs` | 1400, 5600, 15 000 | unscheduled tiers |
| `resend_interval` | 200 ms | must exceed the longest legitimate queueing delay of granted data (≈ `overcommit · 2 · rtt_bytes` at the bottleneck rate, about 100 ms here); the first version used 20 ms and caused spurious retransmission storms |
| `receiver_timeout` | 1 s | silence before an incomplete message is dropped |
| `sender_timeout` | 5 s | silence before an unfinished message fails |
| `control_priority`, `resend_priority` | 7 | |

The timer values are the main place where datacenter intuition does not transfer: Homa's kernel
defaults (a few ms) are hundreds of RTTs at 25 Gbit/s but shorter than one queue drain at
10 Mbit/s.

## Measurement

`experiments/run_experiment.py` builds the incast topology, installs the priority queues, and runs
the same workload over Mini-Homa or TCP. All Mininet hosts share one kernel, so a sender stamps
`time.monotonic_ns()` into each message and the receiver computes one-way latency directly, with
no clock synchronization problem and no difference between transports. `analyze.py` reports, per
message-size bin, delivered fraction and P50/P99/max latency, plus large-message goodput and
overall throughput. P50/P99/max are over delivered messages; "P99 all" also counts messages that
never arrived, as timeouts (see "Final comparison" below).

The TCP comparison uses the same length-prefixed messages over one connection per sender
(`--tcp-mode stream`, how RPC frameworks multiplex) or one connection per message
(`--tcp-mode per-message`).

For debugging, `--trace` makes every Homa host log each packet it sends or receives (time, type,
message id, offset, priority, peer), and `--pcap` runs tcpdump on `rx-eth0` and `s1-eth0`. Each
results directory also records per-band switch counters, edge-link drops, and each host's UDP MIB
counters, so a lost packet can be attributed to the switch, a socket buffer, or the protocol.

## Known limitations of the baseline

These are limitations of the baseline's agreed scope and simplified design, rather than
unimplemented promises in its specification. They provided starting points for the extensions
and evaluations described below, which used continued AI assistance. Entry 0003 in the
interaction record separately documents initial implementation errors corrected before freezing.

- No `PING`/`UNKNOWN`. If every packet of a message is lost (including a single-packet message)
  the receiver has no state to request it; the sender times out and reports failure. If `DONE` is
  lost, the receiver delivered the message but the sender reports failure. And a large message
  that the receiver legitimately does not grant for `sender_timeout` (because the same sender
  keeps producing shorter messages) fails at the sender even though nothing was lost; this was
  observed in every 4-sender run with a message near 1 MB.
- No sender pacing: a sender bursts up to `2·rtt_bytes` at socket speed.
- No incast control for unscheduled bytes: N simultaneous senders put `N·rtt_bytes` into the
  bottleneck queue before any grant can act.
- No starvation guard: pure SRPT can starve the longest message. The kernel module reserves a
  slice of bandwidth for the oldest message.
- Fixed timers: no RTT estimation; loss recovery takes at least `resend_interval` (200 ms).
- `msg_id` restarts at 1 when a sender process restarts; receiver state from the old process
  can collide for up to `receiver_timeout`.
- Python and a single thread: per-packet cost is tens of microseconds, so results are meaningful
  at tens of Mbit/s, not at datacenter rates.

## homa_lite: reliability (PING / UNKNOWN)

The baseline's sender only waits: if it hears nothing about a message for `sender_timeout` it
reports failure. In the 1% loss runs that turned three different situations into failures, all
after exactly 5 s:

| Situation | Baseline result | Count (1% loss, seed 1) |
|---|---|---|
| Receiver delivered the message but its `DONE` was lost (the link drops in both directions) | delivered, sender reports failure | 10 |
| Every packet of the message was lost (all were single-packet messages), so the receiver never knew it | lost | 6 |
| Largest message not granted for 5 s because shorter ones from the same sender kept arriving | lost | 1 (also without loss) |

`homa_lite` adds two header-only packets, following the reference implementation:

- `PING` (sender → receiver): sent for a message after `ping_interval` (300 ms) without any
  packet from the receiver about it, then every `ping_interval`.
- `UNKNOWN` (receiver → sender): "I have no state for this message."

The receiver answers a `PING` from its state for that message:

| Receiver state | Reply | Effect at the sender |
|---|---|---|
| Finished (tombstone) | `DONE` | completes; fixes the lost `DONE` |
| None | `UNKNOWN` | resends the message's unscheduled part; fixes the fully lost message |
| In progress | `GRANT` repeating the current offset | only resets the sender's timeout; a message waiting its SRPT turn no longer fails |

Code structure (all three `homa_lite` changes): `src/homa_lite/` subclasses the baseline and
holds only the changes. `protocol.py` adds the two packet types around the baseline's
encode/decode; `HomaConfig` adds the new parameters; `Sender` adds the PING timer and the
reaction to `UNKNOWN`; `Receiver` adds `_on_ping`, the longer tombstone, the starvation guard
and the RTT-sized grant window (it reimplements the baseline's grant loop for that, see below);
and `Transport` plugs these in through the baseline's `sender_cls` / `receiver_cls` /
`config_cls`, plus overrides of `_read_packets`, `_emit` and `_dispatch` for the new packet
types. `tests/test_lite_sender_receiver.py` runs the baseline's protocol tests against
`homa_lite` (two timer expectations changed on purpose); `test_lite_reliability.py`,
`test_lite_transport.py`, `test_lite_starvation.py` and `test_lite_window.py` cover the new
behavior.

Design decisions:

- `ping_interval` > `resend_interval`. While the receiver expects data, its own `RESEND` timer
  recovers losses first. A `PING` for an in-progress message therefore does not trigger a
  `RESEND`, and it does not reset the resend timer, so repeated PINGs cannot delay recovery. It
  only counts as sign of life against `receiver_timeout`.
- `tombstone_lifetime` (6 s) > `sender_timeout` + `ping_interval`. If the receiver forgot a
  finished message while its sender was still pinging, the reply would be `UNKNOWN` and the
  application would receive the message twice. The baseline's tombstones lasted 1 s.
- The sender still fails a message when nothing at all comes back for `sender_timeout`, so a
  dead or unreachable receiver is still reported.
- Delivery is at least once, and duplicates need a `DONE` and every `PING` reply to be lost for
  `tombstone_lifetime`.
- `UNKNOWN` makes the sender resend only the message's unscheduled part, keeping what it has
  already sent and been granted. An `UNKNOWN` can be stale: the `PING` travels at priority 7 and
  can overtake the message's own unscheduled packets still queued in a lower band. The first
  version reset the message to byte 0 and resent every byte again as grants came back (51 data
  packets for a 43-packet message in a unit test). If the receiver really lost a partly
  received message, its `RESEND` timer asks for the rest. `rx_unknowns` in the sender
  statistics counts these.

Results (default workload, 4 senders, 20 s, seed 1; loss applied in both directions of the
bottleneck link; `homa_lite` here is the reliability change alone, measured before the
starvation guard and the grant window below were added):

| Loss | Transport | Delivered | Sender-reported failures | ≤1.4 KB P99 | 1.4–15 KB P99 | >100 KB P99 |
|---|---|---|---|---|---|---|
| 0% | baseline | 822 / 823 | 1 | 13 ms | 44 ms | 8.2 s |
| 0% | homa_lite | **823 / 823** | **0** | 11 ms | 40 ms | 9.7 s |
| 1% | baseline | 816 / 823 | 17 | 12 ms | 213 ms | 8.5 s |
| 1% | homa_lite | **823 / 823** | **0** | 17 ms | 216 ms | 11.0 s |
| 1% | TCP | 823 / 823 | 0 | 5.2 s | 4.7 s | 5.7 s |
| 3% | baseline | 806 / 823 | 42 | 11 ms | 217 ms | 7.6 s |
| 3% | homa_lite | **823 / 823** | **0** | 311 ms | 221 ms | 11.6 s |
| 3% | TCP | 823 / 823 | 0 | 5.1 s | 4.6 s | 5.6 s |

netem drops packets at random (not seeded), so percentiles move between runs with the same
workload seed: an earlier `homa_lite` run at 1% loss had a small-message P99 of 49 ms. Delivery
and failure counts were the same in every run. Overhead is small: at 3% loss the receiver got
173 PINGs out of about 19,000 packets in the run (under 1%). Even without loss there were 83,
almost all from large messages waiting more than `ping_interval` for their SRPT turn.

No message was delivered twice in any `homa_lite` run.

With all three changes (reliability, starvation guard, grant window; `results/final/`, measured
before the stale-`UNKNOWN` and guard-priority fixes) `homa_lite` again delivered 823 / 823 at
0%, 1% and 3% loss, with no duplicates; small-message P99 was 13, 14 and 308 ms.

TCP with one connection per message (`--tcp-mode per-message`) instead of one per sender, to
remove head-of-line blocking inside a connection: small-message P50 / P99 was 242 ms / 2.5 s
without loss and 234 ms / 2.1 s at 1% loss (stream mode: 291 ms / 6.1 s and 83 ms / 5.2 s). The
P99 improves but the median does not. A new connection's handshake and first data still wait in
the bottleneck's single FIFO, which the large transfers keep full.

Reading the latency columns: the baseline's percentiles are computed over delivered messages
only, so a message it lost does not count against it. `homa_lite` delivers those messages, but
late: a fully lost single-packet message arrives after one `ping_interval` (about 300 ms, or
600 ms if the retry is lost too), which is what raises the small-message P99 under loss. The
same applies to the largest messages: they now finish instead of failing, but after 7–15 s,
because SRPT still starves them. That is a scheduling problem, not a reliability one, and needs
a starvation guard.

## homa_lite: starvation guard

Pure SRPT always grants the messages with the fewest bytes left, so the largest message waits
until nothing shorter needs grants. The baseline also grants only one message per sender, so a
sender's large messages are served one at a time. In the seed-1 workload, sender 2 submitted
messages of 626 KB, 638 KB and 825 KB within a few seconds; the 825 KB one took 10.9 s with
`homa_lite`'s reliability fix alone (0.66 s on an empty link), while TCP delivered it in 2.8 s.

`homa_lite`'s receiver reserves a share `fifo_grant_fraction` (default 10%) of granted bytes for
the oldest message that SRPT is not serving:

- SRPT runs first (`Receiver._srpt_grants`). The receiver adds up how many bytes it granted. Once
  that reaches `fifo_grant_increment · (1 − f) / f`, the oldest message that needs grants and is
  not among SRPT's `overcommit` choices gets one grant of `fifo_grant_increment` (10 KB). The
  guard thus gets a fraction f of all grants, regardless of message size or sender.
- The grant uses the top scheduled priority (3). At the bottom level the bytes would wait in the
  switch behind the same messages that are starving this one.
- The guard keeps the 2 · `rtt_bytes` limit on data in flight per message, and it never saves up
  more than one owed grant, so a quiet period does not turn into a burst later.
- `fifo_grant_fraction = 0` gives pure SRPT, as in the baseline.

The guard sits on top of the SRPT pass: `Receiver._schedule_grants` runs `_srpt_grants` and
then adds the FIFO grant (`src/homa_lite/receiver.py`). `_srpt_grants` is the baseline's grant
loop, reimplemented so the grant window can vary by slot (see the grant window section). Tests
are in `tests/test_lite_starvation.py`.

Results with no loss, three workload seeds; percentiles are `analyze.py`'s (`summary.json` in
each run directory). Large means more than 100 KB: 47, 36 and 35 messages in seeds 1, 2 and 3,
so the P99 is close to the slowest message. Measured before the grant window was added.

| Seed | Transport | Large msgs | Large P50 | Large mean | Large P99 | Large max | Medium (15–100 KB) P99 | Small P99 |
|---|---|---|---|---|---|---|---|---|
| 1 | homa_lite, guard off | 47 | 484 ms | 1478 ms | 9.8 s | 10.9 s | 88 ms | 11 ms |
| 1 | homa_lite, 10% | 47 | 509 ms | 1668 ms | 8.4 s | 8.8 s | 172 ms | 13 ms |
| 1 | homa_lite, 20% | 47 | 566 ms | 1722 ms | 7.2 s | 7.7 s | 121 ms | 14 ms |
| 1 | TCP | 47 | 1395 ms | 1791 ms | 6.5 s | 6.6 s | 6030 ms | 6061 ms |
| 2 | homa_lite, guard off | 36 | 494 ms | 665 ms | 2.7 s | 3.3 s | 55 ms | 7 ms |
| 2 | homa_lite, 10% | 36 | 536 ms | 691 ms | 2.7 s | 3.3 s | 67 ms | 8 ms |
| 2 | homa_lite, 20% | 36 | 529 ms | 692 ms | 2.5 s | 2.6 s | 78 ms | 4 ms |
| 2 | TCP | 36 | 672 ms | 726 ms | 2.1 s | 2.2 s | 940 ms | 1324 ms |
| 3 | homa_lite, guard off | 35 | 521 ms | 670 ms | 2.6 s | 2.8 s | 202 ms | 8 ms |
| 3 | homa_lite, 10% | 35 | 521 ms | 682 ms | 2.6 s | 2.8 s | 220 ms | 6 ms |
| 3 | homa_lite, 20% | 35 | 517 ms | 700 ms | 2.6 s | 2.8 s | 103 ms | 7 ms |
| 3 | TCP | 35 | 717 ms | 777 ms | 1.8 s | 1.8 s | 1573 ms | 1583 ms |

A single seed-1 sweep also tried 5% (large P99 10.1 s) and 30% (7.8 s, but large P50 769 ms).

What this shows:

- The guard matters only when a few very large messages pile up, as in seed 1. There it cuts the
  large-message P99 from 9.8 s to 8.4 s (10%) or 7.2 s (20%), and the slowest message from
  10.9 s to 8.8 s or 7.7 s. In seeds 2 and 3 nothing starves for long, so it changes almost
  nothing.
- It costs the typical large message and the mean a little (seed 1: P50 484 → 509 → 566 ms),
  because bandwidth given to the oldest message is taken from the one SRPT would finish first.
  SRPT minimizes mean completion time; any departure from it raises the mean.
- Small-message latency does not change. Unscheduled data still goes at priorities 4–7, above
  every scheduled grant.
- Mini-Homa's largest messages still finish later than TCP's (large P99 2.5–2.7 s against
  1.8–2.1 s in seeds 2–3), while its median large message is faster (490–540 ms against
  670–720 ms). That is
  SRPT's intended trade-off: the largest messages pay so that everything else finishes sooner,
  and TCP's fair sharing does the opposite. The guard bounds the worst case. It does not remove
  the trade-off.
- Percentiles of a single 20 s run are noisy, especially for the 35–47 large messages; seed 1
  is a heavier workload than seeds 2 and 3 for every transport. Report results across seeds.

The default stays at 10%: it removes most of the extreme case in seed 1 at a small cost to the
median.

## Incast experiments

`run_experiment.py --incast-every S --incast-size B` makes every sender submit one B-byte message
at the same moment every S seconds, on top of the normal workload. `experiments/incast_report.py`
groups those messages by event and reports the burst completion time: from the moment all
senders fire until the last of their messages arrives.

`homa_lite` in these runs has the reliability change and the starvation guard, not yet the
grant window. On this 4 ms path the window equals the baseline's, so the window would not change
these results. Two setups, both at 87% offered load (70% background + 17% bursts), 50 KB per
sender, seed 1:

- 4 senders, normal rate, a burst every 1 s (200 KB per burst, about 160 ms at 10 Mbit/s);
- 8 senders, half the rate each, a burst every 2 s (400 KB per burst, about 320 ms).

| Senders | Transport | Burst time P50 | Burst time max | Small P50 | Small P99 | Switch drops | Delivered |
|---|---|---|---|---|---|---|---|
| 4 | TCP | 5400 ms | 8261 ms | 1356 ms | 7468 ms | 141 | 899 / 899 |
| 4 | baseline | 320 ms | 558 ms | 3.2 ms | 17.6 ms | 521 | 895 / 899 |
| 4 | homa_lite, guard off | 332 ms | 631 ms | 3.4 ms | 17.0 ms | 722 | 899 / 899 |
| 4 | homa_lite | 383 ms | 570 ms | 3.4 ms | 19.9 ms | 652 | 899 / 899 |
| 8 | TCP | 4070 ms | 5500 ms | 331 ms | 5683 ms | 133 | 882 / 882 |
| 8 | baseline | 573 ms | 754 ms | 3.3 ms | 18.8 ms | 837 | 878 / 882 |
| 8 | homa_lite, guard off | 669 ms | 773 ms | 3.4 ms | 18.0 ms | 1176 | 882 / 882 |
| 8 | homa_lite | 637 ms | 829 ms | 3.3 ms | 18.6 ms | 1272 | 882 / 882 |

What this shows:

- Mini-Homa finishes a synchronized burst in about twice its ideal transfer time; TCP takes
  seconds. With one connection per sender, each burst message waits behind whatever large
  message that connection is carrying, and the shared FIFO is full. Small messages keep their
  3 ms median and under 20 ms P99 during incast, against 0.3–1.4 s and 6–7 s for TCP.
- The unscheduled part of the bursts does not overflow anything: all drops are in band 0, the
  lowest scheduled priority. With strict priority, band 0 is served only when every higher band
  is empty, so its grants pile up and overflow the 100-packet limit. The receiver grants up to
  `overcommit` (4) messages · 2 · `rtt_bytes` without knowing that the bottom one cannot drain.
  These drops are recovered by `RESEND`. (This explanation turned out to be incomplete; see
  "homa_lite: incoming budget" below, which measures the cause and fixes most of it.)
- `homa_lite` drops more than the baseline because it carries more data: it completes the
  messages the baseline gives up on (throughput 8.6 against 8.0 Mbit/s). The starvation guard
  costs about 50 ms of median burst time with 4 senders and makes no consistent difference with
  8; these are single runs and differences of this size are within run-to-run variation.
- Buffers differ: TCP's port has one 100-packet FIFO; the priority port has 100 packets per
  band (800 in all). Mini-Homa drops more even so, all of it in one band.

Harness fix found during these runs: `qdisc_drops` summed the drop counter of every qdisc on the
port, but a parent qdisc repeats its children's drops, so each drop was counted twice on a TCLink
port and three times on the priority port (for example 1563 reported for 521 real drops). It
now counts only the netem leaves; on the priority port it now matches the sum of the per-band
counters exactly. `bottleneck_drops` in results made before the fix is inflated by that factor.

## Delay experiments

`--delay` sets the one-way delay of every link. A message crosses two links and the grant comes
back over the same two, so the RTT is 4 × delay: the default 1 ms gives about 4 ms, and the runs
below use 5 ms (20 ms RTT) and 25 ms (100 ms RTT). Default workload, seed 1, no loss.
`homa_lite` here has the reliability change and the starvation guard, with the baseline's fixed
grant window. The next section adds the RTT-sized window.

| RTT | Transport | Delivered | Throughput | Small P50 / P99 | Medium (15–100 KB) P99 | Large P99 | Switch drops |
|---|---|---|---|---|---|---|---|
| 20 ms | TCP | 823 / 823 | 7.71 Mbit/s | 216 ms / 5.2 s | 5.2 s | 5.4 s | 100 |
| 20 ms | baseline | 821 / 823 | 6.81 Mbit/s | 11 / 14 ms | 106 ms | 6.9 s | 0 |
| 20 ms | homa_lite | 823 / 823 | 7.41 Mbit/s | 11 / 15 ms | 120 ms | 8.8 s | 0 |
| 100 ms | TCP | 823 / 823 | 7.68 Mbit/s | 226 ms / 6.6 s | 6.8 s | 7.4 s | 111 |
| 100 ms | baseline | 808 / 823 (15 failed) | 3.25 Mbit/s | 51 / 61 ms | 382 ms | 11.3 s | 0 |
| 100 ms | homa_lite | 813 / 823 (10 unfinished) | 4.03 Mbit/s | 51 / 66 ms | 484 ms | 22.2 s | 0 |
| 100 ms | homa_lite, `rtt_bytes` = 125 KB | 823 / 823 | 7.59 Mbit/s | 64 / 987 ms | 3.5 s | 8.3 s | 22,682 |

The minimum one-way latency is 2 × delay (10 ms and 50 ms), so Mini-Homa's small messages stay
within a few milliseconds of the propagation delay at both RTTs.

What this shows:

- At 20 ms RTT Mini-Homa behaves as at 4 ms: small messages at the propagation floor, nearly full
  throughput, no drops.
- At 100 ms RTT Mini-Homa cannot use the link. Throughput falls to 3–4 Mbit/s with zero drops: the
  link is idle, not congested. `rtt_bytes` is fixed at 10 KB, so a scheduled message never has
  more than 2 · `rtt_bytes` = 20 KB in flight, which is at most 1.6 Mbit/s per message at 100 ms
  RTT, and with `overcommit` = 4 about 6.4 Mbit/s for all granted messages together. The
  bandwidth-delay product is 10 Mbit/s × 100 ms = 125 KB. Large messages fall behind: the
  baseline fails 15 of 47; `homa_lite` keeps them alive (PINGs answered), but 10 were still
  unfinished when the run ended. TCP grows its window to the BDP and is unaffected.
- Setting `rtt_bytes` to the BDP fixes throughput but ruins small-message latency (P99 61 ms →
  987 ms). Every message up to 125 KB is now sent entirely unscheduled, and four granted
  messages may each have 250 KB in flight. The 100-packet bands overflow (22,682 drops, most in
  band 4, where large unscheduled bursts go, and band 7). Band 7 overflows because every
  retransmission is sent at priority 7, the same level as single-packet messages, so recovering
  from the band-4 losses pushes small messages out.
- `rtt_bytes` therefore does two jobs that need different values on a long path: how much a new
  message may send before any grant (should stay small so unscheduled traffic cannot flood the
  switch), and how much data a granted message may have in flight (must cover the BDP to fill
  the link). Real Homa uses one value because a datacenter RTT is a few microseconds. Separating
  the two, or setting the grant window from a measured RTT, is the obvious next step. The fixed
  `resend_interval` (200 ms) is also only twice the RTT here.

## homa_lite: grant window from the measured RTT

The delay experiments showed that `rtt_bytes` does two jobs. `homa_lite` keeps it at 10 KB for
the unscheduled part, and sizes the window of granted data separately:

- RTT measurement (receiver): when the receiver sends a grant it notes the first byte that grant
  allows and the time. When that byte arrives, the difference is one RTT plus any queueing. The
  receiver keeps the minimum per sender, which removes the queueing. Measured in Mininet:
  4.4–4.6 ms, 20.3–20.4 ms and 100.4–100.6 ms for the 4, 20 and 100 ms paths.
- Window: only the top SRPT message gets a larger window, `link_mbps` × min RTT (one BDP) +
  `rtt_bytes`. That is enough for one message to keep the link busy. The other granted messages
  keep the baseline's 2 · `rtt_bytes`, so the lower priority bands do not fill up with granted
  data. With a BDP below `rtt_bytes` (the 4 ms path) the window is exactly the baseline's.
- Grants keep the baseline's rhythm. The receiver grants when the outstanding bytes fall below
  window − `rtt_bytes` and tops up to the window, so each grant adds about `rtt_bytes`.
  `link_mbps` (10) is the receiver's own link rate, which a Homa receiver is assumed to know.
  `adaptive_window = False` restores the baseline's window.

The first version topped the window up from one BDP to two BDPs in a single grant. At 100 ms RTT
that is a 125 KB grant, which the sender sends at 100 Mbit/s straight into a 100-packet band.
Throughput recovered (7.4 Mbit/s), but small-message P99 rose to 564 ms and there were 9,000
drops, 4,111 of them in band 7 from the retransmissions. Topping up in `rtt_bytes` steps fixed
most of that.

Results (default workload, seed 1, no loss):

| RTT | Transport | Delivered | Throughput | Small P99 | Medium (15–100 KB) P99 | Large P99 | Drops |
|---|---|---|---|---|---|---|---|
| 4 ms | homa_lite, fixed window | 823 / 823 | 7.71 Mbit/s | 11 ms | 82 ms | 9.7 s | 350 |
| 4 ms | homa_lite, adaptive window | 823 / 823 | 7.72 Mbit/s | 11 ms | 158 ms | 9.4 s | 323 |
| 20 ms | homa_lite, fixed window | 823 / 823 | 7.41 Mbit/s | 15 ms | 120 ms | 8.8 s | 0 |
| 20 ms | homa_lite, adaptive window | 823 / 823 | 7.71 Mbit/s | 25 ms | 144 ms | 9.1 s | 415 |
| 100 ms | TCP | 823 / 823 | 7.68 Mbit/s | 6.6 s | 6.8 s | 7.4 s | 111 |
| 100 ms | baseline | 808 / 823 | 3.25 Mbit/s | 61 ms | 382 ms | 11.3 s | 0 |
| 100 ms | homa_lite, fixed window | 813 / 823 | 4.03 Mbit/s | 66 ms | 484 ms | 22.2 s | 0 |
| 100 ms | homa_lite, adaptive window | **823 / 823** | **7.66 Mbit/s** | 142 ms | 759 ms | 13.3 s | 2,672 |
| 100 ms | homa_lite, `rtt_bytes` = BDP | 823 / 823 | 7.59 Mbit/s | 987 ms | 3.5 s | 8.3 s | 22,682 |

(The adaptive-window rows were measured before the stale-`UNKNOWN` and guard-priority fixes. The
4 ms "fixed window" row is the earlier reliability-only run at the same settings; the
20 ms and 100 ms "fixed window" rows are the runs from the delay experiments above.)

What this shows:

- At 100 ms RTT the adaptive window brings throughput from 4.0 to 7.7 Mbit/s, the same as TCP,
  and every message is delivered. Small messages pay for it (P99 66 → 142 ms) but stay far ahead
  of TCP (6.6 s), and far ahead of simply raising `rtt_bytes` (987 ms).
- At 4 ms the window is identical to the baseline's, so the differences in that row are
  run-to-run variation (the medium bin has only 42 messages, so its P99 is one message). At
  20 ms the top message's window grows from 20 KB to about 35 KB. Throughput rises a little,
  and drops appear in band 1.
- The remaining drops at 100 ms are in bands 1–3. When a shorter message arrives, the message
  that had the large window is demoted to a lower priority. The data it already has in flight,
  up to one BDP, then waits in a lower band behind the new top message, and that band can
  overflow. A next step would be to shrink a demoted message's window gradually, or to cap the
  total granted data across all messages at about one BDP. The incoming budget below does the
  second, and removes most of these drops.

## homa_lite: incoming budget

Under 8-sender incast (`--senders 8 --rate 5 --incast-every 2`) `homa_lite` still dropped packets
at the bottleneck: 1,273, 174 and 76 per run over seeds 1 to 3 (before the budget, at `a8bd85b`),
nearly all at priority 0. `RESEND` recovers them, but each drop costs a retransmission and delay.

### Measuring the cause

The receiver records its incoming bytes (`Receiver.incoming_bytes`): everything it has granted,
or a sender has sent unscheduled, that has not arrived yet, summed over all active messages. A
sender sends whole packets, so a message can receive up to one packet more than it was granted;
each message counts from zero up. The receiver also records the part held by demoted messages:
messages that were granted beyond their unscheduled bytes, still need grants, and are outside
the `overcommit` messages SRPT chose in its last grant pass. Each run writes the peaks to
`receiver_stats.json` (`rx_peak_incoming`, `rx_peak_incoming_demoted`) and the time series to
`receiver_incoming.csv`; `experiments/plot_incoming.py` plots it. The measurement costs about
1.3 µs per grant pass (a first version that sorted the messages again cost 4 µs), and drops in
runs with and without it overlap. Tests: `tests/test_lite_incoming.py`.

Incast, no budget, seeds 1 to 3 (commit `e10e4db`):

| Seed | Peak incoming | Peak held by demoted messages | Time above 140 KB | Priority-0 drops | Duplicate data |
|---|---|---|---|---|---|
| 1 | 161 KB | 90 KB | 102 ms | 1,332 | 1,194 KB |
| 2 | 145 KB | 59 KB | 5 ms | 189 | 735 KB |
| 3 | 121 KB | 50 KB | 0 ms | 255 | 580 KB |

![Incoming bytes during incast, seed 3](figures/incast-incoming.png)

What this shows:

- The receiver limits each message's window (2 · `rtt_bytes`) but not the total. The total rises
  at every burst, and demoted messages hold up to 50 to 90 KB of it: data granted while they were
  in SRPT's top four, still on its way after shorter messages pushed them out, now waiting at a
  low priority. The earlier explanation in "Incast experiments" (four 20 KB windows) was
  incomplete: 80 KB is less than one 100-packet queue (140 KB).
- The total is not the whole story. Seed 3 never went above 140 KB, yet dropped 255 packets at
  priority 0. The runs received 0.6 to 1.2 MB of duplicate data with no link loss. Our explanation:
  data that waits in the lowest queue for more than `resend_interval` (200 ms) triggers the
  receiver's resend timer; the copy is resent at priority 7 and arrives first, while the original
  still occupies the queue, which the receiver no longer counts. With fast loss recovery off
  (`gap_timer=0,fast_resend=0`, commit `0360126`) the runs still received 0.5 to 1.2 MB of
  duplicates, and there were no `UNKNOWN` replies, so most duplicates come from the baseline's
  resend timer.
- Drops vary a lot between runs of the same seed (from 38 to 149 in one sweep setting below), so
  every comparison below uses three seeds and, under incast, two runs each.

### Design

`max_incoming` (`src/homa_lite/config.py`, default 40,000 bytes) limits the total incoming bytes.
In `Receiver._srpt_grants` the receiver computes the current total, and for each message in SRPT
order grants only what still fits; once the budget is used up, later messages wait too, so the
shortest message always gets the budget first. Unscheduled bytes count toward the total, so the
receiver holds back grants while a burst's unscheduled data arrives.

- The limit is never below the top message's window plus `rtt_bytes`
  (`Receiver._incoming_limit`). On a 100 ms path that window is one bandwidth-delay product
  (125 KB), and a smaller limit would bring back the throughput problem the RTT-sized window
  fixed.
- The starvation guard obeys the limit. In the first version SRPT used the whole budget on every
  pass and the guard never got a turn (0 bytes granted in a test where it granted 280 KB without
  the budget). Now, when the guard is owed a grant and a message is waiting for one, SRPT keeps
  `fifo_grant_increment` (10 KB) free for it.
- `max_incoming = 0` turns the limit off; then `homa_lite` sends exactly the same packets as
  before (`tests/test_lite_budget.py`).

### Choosing the limit

`experiments/run_budget_sweep.sh` runs incast with four limits and two alternatives (overcommit 2,
and the computed cutoffs of `--auto-cutoffs`), seeds 1 to 3, two runs each, 42 runs at `3384795`;
`experiments/budget_report.py` summarizes them. Median over the six runs, range in parentheses
(full table in [incoming-budget/sweep.md](incoming-budget/sweep.md)):

| Setting | Priority-0 drops | Duplicates | Peak incoming | Burst time P50 | Small P99 | Throughput |
|---|---|---|---|---|---|---|
| No budget | 165 (79–1,463) | 828 KB | 147 KB | 532 ms | 20 ms | 7.91 Mbit/s |
| 40 KB | 52 (18–743) | 678 KB | 124 KB | 474 ms | 11 ms | 7.82 Mbit/s |
| 60 KB | 102 (32–1,148) | 688 KB | 97 KB | 499 ms | 14 ms | 7.91 Mbit/s |
| 80 KB | 168 (38–1,269) | 817 KB | 111 KB | 542 ms | 17 ms | 7.91 Mbit/s |
| 120 KB | 214 (128–1,391) | 860 KB | 132 KB | 554 ms | 20 ms | 7.91 Mbit/s |
| Overcommit 2 | 0 | 764 KB | 140 KB | 470 ms | 15 ms | 7.92 Mbit/s |
| Computed cutoffs | 209 (87–1,425) | 806 KB | 147 KB | 553 ms | 25 ms | 7.88 Mbit/s |

![Budget sweep, per seed](figures/budget-sweep.png)

- 40 KB cut priority-0 drops in every seed (medians of two runs: seed 1 about 1,420 to 710, seed 2
  165 to 53, seed 3 98 to 20), made bursts about 11% faster and halved the small-message P99. The
  one cost was throughput in the heaviest seed (8.28 to 7.83 Mbit/s).
- Larger limits help less, and 80 KB or more changes almost nothing: the total rarely reaches
  them. The peak incoming stays above the limit because the unscheduled bytes of eight messages
  starting at once cannot be held back.
- Overcommit 2 removes the priority-0 drops under incast. Computed cutoffs make no clear
  difference.

`experiments/run_budget_conditions.sh` then ran no budget, 40 KB and overcommit 2 in three more
conditions, seeds 1 to 3, at `d402586` (tables in [incoming-budget/](incoming-budget/)):

| Condition | Setting | Switch drops | Small P99 | Medium P99 | Large P99 | Throughput |
|---|---|---|---|---|---|---|
| No loss | no budget | 0 (0–324) | 9.0 ms | 107 ms | 2.6 s | 6.88 |
| No loss | 40 KB | 0 (0–362) | 9.2 ms | 92 ms | 2.6 s | 6.88 |
| No loss | overcommit 2 | 0 (0–69) | 7.2 ms | 101 ms | 2.6 s | 6.88 |
| 1% loss | no budget | 125 | 57 ms (11–307) | 241 ms | 2.5 s | 6.88 |
| 1% loss | 40 KB | 146 | 12 ms | 245 ms | 2.9 s | 6.88 |
| 1% loss | overcommit 2 | 129 | 47 ms | 243 ms | 2.7 s | 6.81 |
| 100 ms RTT | no budget | 1,378 | 145 ms | 633 ms | 3.5 s | 6.83 |
| 100 ms RTT | 40 KB | **11** | 95 ms | 307 ms | 3.8 s | 6.83 |
| 100 ms RTT | overcommit 2 | 1,944 | 152 ms | 885 ms | 4.8 s | 6.83 |

- Without loss and at 1% loss neither changes much; differences are within the seed ranges (the
  1% loss small-message P99 sits on the edge of a lost message and moves between seeds).
- On the 100 ms path the budget removes most drops and halves the medium-message P99 at the same
  throughput. There the limit is about 145 KB (the floor), and it holds the top message's large
  window and the data of demoted messages together. Overcommit 2 makes that path worse.
- So the budget, not overcommit 2, became the default.

Remaining limits: the receiver cannot control unscheduled bytes, so the total still reaches about
124 KB when eight messages start at once. And Homa grants several messages at once because a
granted sender may be busy sending to another receiver; in this topology every sender talks to
one receiver, so our runs cannot show what a small budget or a small overcommit costs in that case.

## Final comparison

Every transport in every condition with three workload seeds: 6 conditions × 4 transports ×
3 seeds = 72 runs. Default workload (4 senders, 20 s, about 7 Mbit/s offered on the 10 Mbit/s
bottleneck) unless the condition changes it.

| Condition | Options |
|---|---|
| No loss, 4 ms RTT | (defaults) |
| 1% loss / 3% loss | `--loss 1` / `--loss 3` |
| Incast, 8 senders | `--senders 8 --rate 5 --incast-every 2` (50 KB from every sender at once, every 2 s) |
| 100 ms RTT | `--delay 25ms` |
| 100 ms RTT and 1% loss | `--delay 25ms --loss 1` |

Transports: TCP with one connection per sender (stream), TCP with one connection per message,
the Mini-Homa baseline, and `homa_lite` with all its changes: reliability, starvation guard,
RTT-sized grant window, fast loss recovery (#9) and the 40 KB incoming budget. The computed
cutoffs (#8) are off, as by default; their own comparison is in
[computed-cutoffs/tables.md](computed-cutoffs/tables.md).

Code versions: the TCP and baseline runs are from `4b559dc`, the `homa_lite` runs from
`abab5b8`, rerun after the incoming budget was made the default. Between the two commits nothing
the TCP and baseline runs use changed (`src/homa_baseline/`, `tcp_app.py`, the topology, the
switch queues and the workload are identical), so those 54 runs stand. `final_report.py` warns
about the two commits for this reason. To reproduce:

```bash
bash experiments/run_final.sh results/final       # about 45 minutes; finished runs are skipped
docker compose run --rm dev python3 experiments/final_report.py results/final --figures results/final/figures
# after a homa_lite change, rerun only its 18 runs (about 12 minutes):
rm -rf results/final/*/homa_lite && bash experiments/run_final.sh results/final
```

`final_report.py` reports, for each condition and transport, the median over the three seeds and
the range (min–max). The full output is in [final-comparison/tables.md](final-comparison/tables.md)
and one row per run in [final-comparison/runs.csv](final-comparison/runs.csv). In the figures the
bars are medians and the whiskers the min–max over seeds.

### Changes to the measurement for this comparison

- **Lost messages count as timeouts in P99.** `analyze.py` used to compute percentiles over
  delivered messages only, so a transport that lost its slowest messages could show a better P99
  than one that delivered them late. Every P99 here counts all messages sent; a message that never
  arrived counts as infinitely late, and a P99 that lands on one is shown as "lost". The old
  delivered-only P99 is still printed next to it.
- **TCP receiver fix.** `tcp_app.py` reads each frame with a socket timeout so it can notice the
  end of the run. When the timeout fired in the middle of a frame, the bytes already read were
  thrown away and the frame was lost (one run of a first, discarded batch lost 1 of 823 messages
  this way). `read_exact` now keeps waiting with the partial frame
  (`tests/test_tcp_app.py`). With the fix, TCP per message delivered every message in all
  18 runs.
- **One batch at a time.** The first full batch was invalid: an earlier batch was still running,
  so two experiments shared the machine and wrote into the same directories. `run_final.sh` now
  takes a lock on the output directory and refuses to start a second batch.

### Results (medians over 3 seeds)

Small-message (≤ 1.4 KB) P99:

| Condition | TCP stream | TCP per message | Baseline | homa_lite |
|---|---|---|---|---|
| No loss | 1.4 s | 1.2 s | 9.0 ms | 8.1 ms |
| 1% loss | 1.9 s | 1.2 s | lost | 11 ms |
| 3% loss | 1.9 s | 1.3 s | lost | 310 ms |
| Incast, 8 senders | 1.7 s | 1.3 s | 18 ms | 12 ms |
| 100 ms RTT | 4.9 s | 1.8 s | 59 ms | 87 ms |
| 100 ms RTT, 1% loss | 12.2 s | 1.5 s | 64 ms | 97 ms |

Large-message (> 100 KB) P99:

| Condition | TCP stream | TCP per message | Baseline | homa_lite |
|---|---|---|---|---|
| No loss | 2.1 s | 1.9 s | 2.7 s | 2.7 s |
| 1% loss | 2.3 s | 2.2 s | 3.6 s | 3.3 s |
| 3% loss | 2.4 s | 3.5 s | 5.6 s | 5.3 s |
| Incast, 8 senders | 2.3 s | 3.3 s | 4.5 s | 4.2 s |
| 100 ms RTT | 5.2 s | 5.2 s | lost | 3.5 s |
| 100 ms RTT, 1% loss | 12.4 s | 6.2 s | lost | 3.8 s |

Throughput (Mbit/s) and messages lost (%):

| Condition | TCP stream | TCP per message | Baseline | homa_lite |
|---|---|---|---|---|
| No loss | 6.88 / 0 | 6.88 / 0 | 6.88 / 0 | 6.88 / 0 |
| 1% loss | 6.67 / 0 | 6.78 / 0 | 6.81 / 1.0 | 6.88 / 0 |
| 3% loss | 6.88 / 0 | 6.67 / 0 | 6.67 / 2.4 | 6.84 / 0 |
| Incast, 8 senders | 7.95 / 0 | 7.81 / 0 | 7.93 / 0 | 7.91 / 0 |
| 100 ms RTT | 6.86 / 0 | 6.76 / 0 | 3.25 / 1.3 | 6.83 / 0 |
| 100 ms RTT, 1% loss | 5.47 / 0 | 6.70 / 0 | 3.18 / 1.8 | 6.72 / 0 |

![Small-message P99](figures/final-small-p99.png)
![Large-message P99](figures/final-large-p99.png)
![Throughput](figures/final-throughput.png)
![Messages lost](figures/final-lost.png)

What this shows:

- **Delivery.** `homa_lite` delivered every message in all 18 of its runs. The baseline lost
  1.0–2.4% of messages under loss and at 100 ms RTT. TCP lost messages in one run: stream TCP at
  100 ms RTT and 1% loss, seed 3, where one connection was stuck behind a 664 KB message and its
  last 24 messages were never sent before the run ended.
- **Small messages.** Both Homa versions keep small-message P99 in milliseconds without loss and
  during incast (baseline 9 and 18 ms, `homa_lite` 8.1 and 12 ms), against 1.2–1.7 s for TCP.
  Under loss the baseline's P99 is "lost", because a lost single-packet message cannot be
  recovered. `homa_lite` recovers it, but only through the sender's 300 ms `PING`: fast loss
  recovery repairs gaps in messages the receiver knows about, and the receiver never learns of a
  message whose only packet was lost. The 3% loss P99 of 310 ms is that timer (range
  309–310 ms). At 1% loss about 1% of small messages are lost, so the P99 falls on the edge and
  varies between seeds (11–309 ms). On the 100 ms path `homa_lite`'s 87 ms is within 40 ms of the
  50 ms one-way delay; the baseline's 59 ms looks better, but it loses 1.3% of its messages and
  reaches half the throughput.
- **100 ms RTT.** The baseline's fixed grant window caps throughput at 3.25 Mbit/s and its large
  messages time out. `homa_lite`'s RTT-sized window reaches 6.83 Mbit/s, the same as TCP, and has
  the lowest large-message P99 of the four (3.5 s, TCP 5.2 s). The incoming budget removed most of
  the drops the large window used to cause there (see below).
- **Long RTT with loss** is where stream TCP does worst: 5.5 Mbit/s, small P99 12 s, large P99
  12 s. `homa_lite` keeps 6.7 Mbit/s and a large P99 of 3.8 s.
- **Large messages on the short path** still finish later with Mini-Homa than with TCP (no
  loss: 2.7 s against 1.9–2.1 s; 3% loss: 5.3 s against 2.4–3.5 s). SRPT serves shorter messages
  first. The starvation guard bounds the worst case but does not close the gap. At 3% loss the
  P99 was 3.8 s before the budget, within overlapping ranges (3.8–9.3 s with the budget,
  3.5–9.4 s without). A possible reason is that lost packets count as incoming until they are
  recovered, so the budget may hold back grants during recovery; this is not tested.
- **Incast.** Both Homa versions finish a synchronized burst in about half a second (median
  484 ms for the baseline, 489 ms for `homa_lite`), against 1.3–1.4 s for TCP. `homa_lite` drops
  far less than before the budget (median 59 per run, range 10–744).

Effect of the later `homa_lite` changes on the final runs, median (range) over the same three
seeds. Fast loss recovery: `4b559dc` (before) to `a8bd85b` (after). Incoming budget: `a8bd85b`
(before) to `abab5b8` (after).

| Change | Condition | Metric | Before | After |
|---|---|---|---|---|
| Fast loss recovery | 1% loss | Large goodput | 3.35 (2.59–3.56) Mbit/s | 4.26 (3.56–5.69) Mbit/s |
| Fast loss recovery | 3% loss | Large goodput | 1.95 (1.92–2.30) Mbit/s | 3.13 (2.31–3.56) Mbit/s |
| Incoming budget | Incast | Switch drops | 174 (76–1,273) | 59 (10–744) |
| Incoming budget | Incast | Burst time P50 | 597 ms | 489 ms |
| Incoming budget | Incast | Small P99 | 24 ms | 12 ms |
| Incoming budget | 100 ms RTT | Switch drops | 1,356 (1,228–3,671) | 55 (5–206) |
| Incoming budget | 100 ms RTT | Medium P99 | 642 ms | 377 ms |
| Incoming budget | 100 ms RTT, 1% loss | Switch drops | 1,564 (778–2,233) | 141 (126–297) |

The controlled comparisons, with each change off and on at the same commit, are in
[fast-resend/tables.md](fast-resend/tables.md) and in "homa_lite: incoming budget" above.

Notes on reading the numbers:

- Under loss, "switch drops" in the tables include netem's random losses, which hit every
  priority; only the no-loss and incast drop counts are queue overflows alone.
- Throughput is close to the offered load in most conditions, so it mainly shows whether a
  transport kept up with the workload, not its peak rate.
- netem's loss is random and not seeded, and TCP's percentiles vary widely between seeds (small
  P99 without loss: 1.3–6.4 s). Differences smaller than the ranges in
  [final-comparison/tables.md](final-comparison/tables.md) should not be read as real.

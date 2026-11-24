# Mini-Homa design and specification

This is the written specification the AI baseline (`src/homa_baseline/`) was implemented from.
It follows the project proposal and borrows its mechanisms from the reference user-space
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
overall throughput.

The TCP comparison uses the same length-prefixed messages over one connection per sender
(`--tcp-mode stream`, how RPC frameworks multiplex) or one connection per message
(`--tcp-mode per-message`).

For debugging, `--trace` makes every Homa host log each packet it sends or receives (time, type,
message id, offset, priority, peer), and `--pcap` runs tcpdump on `rx-eth0` and `s1-eth0`. Each
results directory also records per-band switch counters, edge-link drops, and each host's UDP MIB
counters, so a lost packet can be attributed to the switch, a socket buffer, or the protocol.

## Known limitations of the baseline

These follow from the specification, not from bugs, and are the starting points for the
student work the proposal describes.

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

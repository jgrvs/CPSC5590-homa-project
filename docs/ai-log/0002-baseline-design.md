# 0002: Baseline design from the proposal and the reference implementation

- **Date:** 2026-11-02
- **Who:** Josiah
- **Tool / model:** Claude Code (Fable 5.1)
- **Stage:** architecture
- **Related commit / PR:** the PR that adds `src/homa_baseline/` and `docs/design.md`

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Asked AI to use the project proposal, the Homa reference implementation, and background
sources to propose a design and diagram before implementation. The task was to establish the
baseline architecture, protocol rules, priorities, and experiment setup. The recorded scope
left PING/UNKNOWN recovery for later work beyond the baseline; AI produced the proposed design
and checked DSCP and priority-queue assumptions.

## What the AI produced

It read the proposal, the position paper, the LWN article, and `Protocol.h`, `Sender.cc`,
`Receiver.cc` and `Policy.cc` from the reference repository, then proposed the design now in
`docs/design.md`: five packet types, byte-offset grants, the per-sender SRPT candidate rule with
overcommitment 4, the unscheduled/scheduled priority split copied from `Policy.cc`, receiver-driven
`RESEND` that doubles as a grant, and an `htb → prio → netem` chain to emulate switch priority
queues. Before proposing, it ran a spike in the dev container to confirm two assumptions: Python
can set DSCP per packet with `sendmsg` ancillary data, and `tc` u32 filters on the bridge port
classify those packets into eight `prio` bands.

## What worked

- The mapping from the reference C++ (packet indexes, `MessageBucket`s, per-peer scheduling) to a
  small Python design was faithful and explained each borrowed rule, including the non-obvious
  `unusedPriorities` trick that puts a lone scheduled message at the *lowest* level.
- The spike caught a real risk early: without the `prio` qdisc the "priorities" would be a header
  field the network ignores.
- The shared-kernel-clock trick for one-way latency in Mininet avoids a clock-sync problem that
  would otherwise make Homa-vs-TCP latency comparisons unreliable.

## What failed or was incomplete

- The first draft imported `LinuxBridge` from the wrong module in the spike script and had a
  docstring over its own line-length limit; both were caught by running the code, not by reading.
- The design listed the receiver's timeout rule ("only when waiting on the sender") correctly,
  but the implementation that followed did not honor it. See entry 0003.
- The AI proposed `resend_interval = 20 ms` by analogy with datacenter Homa. That is shorter than
  the queueing delay a low-priority window sees on a 10 Mbit/s link and caused a retransmission
  storm in the first measurement. See entry 0003.

## What we changed

Accepted the design with one scoping decision: `PING`/`UNKNOWN` (needed to recover when every
packet of a message is lost, or when `DONE` is lost) stays out of the baseline, since the proposal
assigns reliability under loss to the student phase. The rest of the student backlog from the
"known limitations" section of `docs/design.md` was agreed at the same time.

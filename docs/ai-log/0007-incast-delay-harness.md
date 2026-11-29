# 0007: Incast and delay experiments, harness fixes

- **Date:** 2026-11-24
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** debugging, docs

## Student contribution

I requested the incast and delay investigations and reviewed the experiment configurations,
measurement tools, explanations, and results. I understood how synchronized arrivals,
queueing, retransmissions, and path delay affected the observed behavior. I evaluated the
harness corrections, including drop accounting and code-version recording, and requested
additional checks before relying on the comparisons.

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Requested incast and delay experiments to investigate how the baseline and extensions behaved
under realistic network conditions. AI assisted with experiment execution, burst-completion
measurement, and analysis. The investigation exposed limitations in grant sizing and incast
behavior, as well as incorrect drop accounting and incomplete code-version recording in the
harness. Those measurement issues were corrected before drawing further conclusions.

## What the AI produced

- Incast runs with 4 and 8 senders, where all senders send a 50 KB message at the same moment,
  and `experiments/incast_report.py`, which reports how long each burst takes to arrive in full.
- Delay runs at 20 ms and 100 ms RTT, including one with `rtt_bytes` raised to the
  bandwidth-delay product (125 KB).
- Results and analysis in `docs/design.md` ("Incast experiments", "Delay experiments").

## What worked

- Incast: Mini-Homa finished a synchronized burst in 320 to 670 ms, against 4.1 to 5.4 s for TCP, while
  small messages kept a 3 ms median.
- Delay: the runs showed that `rtt_bytes` does two jobs (the unscheduled amount and the grant
  window). Raising it to 125 KB fixed throughput at 100 ms (7.59 Mbit/s) but caused 22,682 drops
  and a small-message P99 of 987 ms. That result led to sizing the window separately (entry 0006).

## What failed or was incomplete

1. **The harness counted every switch drop two or three times.** It added up the drop counter of
   every queue layer on the port, but a parent layer repeats its children's drops: twice on a
   TCP port (htb → netem), three times on the priority port (htb → prio → netem). Example: 1,563
   reported for 521 real drops. Found while comparing the total with the per-band counters.
2. **Runs did not record whether the code was committed.** Every result showed the same commit
   hash even though `homa_lite` changed three times, so results could not be traced to a code
   version. Found in a review of the whole project.
3. **Incast was measured but not improved.** `homa_lite` dropped more than the baseline (it
   completes more messages, so it carries more data), all in the lowest priority band. The
   explanation written at the time (4 messages × 2 × `rtt_bytes` granted without a total limit)
   does not fully add up: 80 KB is less than one band's 140 KB queue. This is checked in entry
   0009.

## What we changed

- `qdisc_drops` now counts only the netem leaves, where packets are actually dropped; on the
  priority port it now equals the sum of the per-band counters. Earlier `bottleneck_drops` values
  are documented as inflated.
- `meta.json` records the commit with a `-dirty` suffix when the tree has uncommitted changes.
- Incast drops are left as the open problem for the student improvement (entry 0009).

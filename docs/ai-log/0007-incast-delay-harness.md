# 0007: Incast and delay experiments, review and harness fixes

- **Date:** 2026-11-24
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** debugging, docs

## Our part

- I asked for incast and delay experiments to test the system under realistic conditions from our
  proposal.
- I then asked for a review of the whole project "like a critic instructor", checked against the
  proposal. It found real problems (below and in entries 0004 to 0006).
- Before committing, I asked three things: that nothing in the repo claims AI authorship, that
  everything committed is correct, and that none of Josiah's work was changed.

## Student contribution

I requested the incast and delay investigations and reviewed the experiment configurations,
measurement tools, explanations, and results. I understood how synchronized arrivals,
queueing, retransmissions, and path delay affected the observed behavior. I evaluated the
harness corrections, including drop accounting and code-version recording, and requested
additional checks before relying on the comparisons.

## Prompt summary

Requested incast and delay experiments to investigate how the baseline and extensions behaved
under realistic network conditions. AI assisted with experiment execution, burst-completion
measurement, and analysis. The investigation exposed limitations in grant sizing and incast
behavior, as well as incorrect drop accounting and incomplete code-version recording in the
harness. Those measurement issues were corrected before drawing further conclusions.

## What the AI produced

- Incast runs with 4 and 8 senders, `experiments/incast_report.py`, delay runs at 20 and 100 ms,
  and the results in `docs/design.md`.
- The review: a list of problems with evidence, and the fixes for the ones we approved.

## What worked

- Incast: Mini-Homa finished a burst in 320 to 670 ms, against 4.1 to 5.4 s for TCP.
- Delay: raising `rtt_bytes` to 125 KB fixed throughput at 100 ms but caused 22,682 drops, which
  showed that the window had to be sized separately (entry 0006).

## What failed or was incomplete

1. **The harness counted every switch drop two or three times**, because parent queues repeat
   their children's drops (1,563 reported for 521 real drops).
2. **Runs did not record whether the code was committed**, so results could not be traced to a
   code version. Found by the review.
3. **The incast drops were measured but not fixed**, and the explanation written then (four
   windows of 20 KB) did not add up: 80 KB is less than one 140 KB queue. Checked in entry 0009.

## What we changed

- Drops are now counted only where packets are actually dropped.
- Each run records its commit, marked "-dirty" when the code is not committed.
- I took the incast drops as my own improvement (entry 0009).

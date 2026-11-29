# 0005: Starvation guard for large messages

- **Date:** 2026-11-24
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** extension code, tests, debugging

## Student contribution

I reviewed and understood the starvation-guard implementation, its interaction with SRPT,
and the purpose of reserving service for older messages. I evaluated the comparisons of
grant shares, the effects on large-message latency, and the remaining trade-offs. Claude
assisted with the proposed mechanism, code, tests, and analysis; my contribution included
understanding and evaluating those outputs and the revisions described below.

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Requested help addressing starvation of large messages under shortest-remaining-first
scheduling. AI produced a proposed guard, implementation, tests, and comparisons of grant
shares. The interaction also involved correcting test assumptions, a mislabeled percentile,
and grant-priority handling. The evaluation recorded both progress for large messages and
the remaining latency trade-offs, rather than assuming the extension improved every metric.

## What the AI produced

- A starvation guard in `src/homa_lite/receiver.py`: 10% of granted bytes go to the oldest
  message that SRPT is not serving (`fifo_grant_fraction`, 0 turns it off). The guard's grants
  use the top scheduled priority.
- Tests in `tests/test_lite_starvation.py`.
- A sweep of the guard's share (0, 5, 10, 20, 30%) and repeat runs with three workload seeds.

## What worked

- In seed 1, where one sender submits 626 KB, 638 KB and 825 KB messages within a few seconds,
  the guard cut the large-message P99 from 9.8 s to 8.4 s (10%) or 7.2 s (20%).
- Small messages were not affected (unscheduled data still goes above every grant).
- With the guard disabled, the guard-specific tests fail.

## What failed or was incomplete

1. **The first version pushed a single message past the in-flight limit** (2 × `rtt_bytes` of
   granted but unreceived data). One of the baseline's own tests, rerun against `homa_lite`,
   caught it.
2. **The first two starvation tests measured at the wrong moment**, so they did not test what
   they claimed to.
3. **The results table labelled the maximum as "P99".** The numbers came from a quick script
   with a different percentile method from the project's `analyze.py`; for seed 1 the table
   said 10.9 s where the real P99 was 9.8 s. Found in a later review of the whole project.
4. **A guard grant's priority was not remembered**, so a later `RESEND` for those bytes used the
   wrong priority. Also found in that review.
5. **The guard does not close the gap to TCP.** Mini-Homa's largest messages still finish later
   than TCP's (seeds 2 and 3: 2.5 to 2.7 s against 1.8 to 2.1 s P99), while its median large message is
   faster. This is SRPT's trade-off, not a bug, but it had to be stated plainly.

## What we changed

- The guard applies only to messages SRPT is not serving, and keeps the same 2 × `rtt_bytes`
  in-flight limit as SRPT's grants. It never saves up more than one owed grant, so a quiet period
  does not become a burst.
- The tests were rewritten to define starvation as "SRPT is not serving the message".
- The table was rebuilt from `analyze.py`'s `summary.json`, with the maximum as its own column.
- The guard now stores the priority it granted at on the message.
- The default stays at 10%: it removes most of the extreme case in seed 1 for a small cost to the
  median (seed 1 large P50 484 → 509 ms). Any departure from SRPT raises the mean, because SRPT
  minimizes mean completion time.

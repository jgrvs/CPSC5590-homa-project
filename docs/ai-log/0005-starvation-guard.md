# 0005: Starvation guard for large messages

- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** extension code, tests, debugging

## Our part

- After reliability, I chose the large-message tail as the next problem: with SRPT, one 825 KB
  message took 10.9 s.
- The guard was compared over several shares and three seeds before a default was kept.
- Josiah had started his own starvation guard; we agreed to keep this one and he moved to faster
  loss recovery.
- The review I asked for found two of the problems below (the mislabeled table and the guard
  priority).

## Student contribution

I reviewed and understood the starvation-guard implementation, its interaction with SRPT,
and the purpose of reserving service for older messages. I evaluated the comparisons of
grant shares, the effects on large-message latency, and the remaining trade-offs. Claude
assisted with the proposed mechanism, code, tests, and analysis; my contribution included
understanding and evaluating those outputs and the revisions described below.

## Prompt summary

Requested help addressing starvation of large messages under shortest-remaining-first
scheduling. AI produced a proposed guard, implementation, tests, and comparisons of grant
shares. The interaction also involved correcting test assumptions, a mislabeled percentile,
and grant-priority handling. The evaluation recorded both progress for large messages and
the remaining latency trade-offs, rather than assuming the extension improved every metric.

## What the AI produced

- A guard in `src/homa_lite/receiver.py` that gives 10% of granted bytes to the oldest message
  SRPT is not serving (`fifo_grant_fraction`), and tests in `tests/test_lite_starvation.py`.
- A sweep of the share (0, 5, 10, 20, 30%) and repeat runs with three seeds.

## What worked

- In seed 1 the guard cut the large-message P99 from 9.8 s to 8.4 s (10%) or 7.2 s (20%).
- Small messages were not affected.
- With the guard disabled, the guard tests fail.

## What failed or was incomplete

1. **The first version pushed one message past the in-flight limit** (2 × `rtt_bytes`). A
   baseline test rerun against homa_lite caught it.
2. **The first two starvation tests measured at the wrong moment.**
3. **The results table labelled the maximum as "P99"** (10.9 s instead of the real 9.8 s), from a
   quick script with a different percentile method. Found by the review I asked for.
4. **A guard grant's priority was not remembered**, so a later RESEND used the wrong priority.
   Also found by that review.
5. **The guard does not close the gap to TCP.** The largest messages still finish later than
   TCP's (seeds 2 and 3: 2.5 to 2.7 s against 1.8 to 2.1 s P99). This is SRPT's trade-off and had
   to be stated plainly.

## What we changed

- The guard applies only to messages SRPT is not serving and keeps the same in-flight limit.
- The tests define starvation as "SRPT is not serving the message".
- The table was rebuilt from `analyze.py`'s own numbers, with the maximum as its own column.
- The guard now stores the priority it granted at.
- We kept 10% as the default: it removes most of the extreme case in seed 1 for a small cost to
  the median (484 to 509 ms).

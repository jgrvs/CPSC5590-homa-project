# 0007: Incast experiments, review and measurement fixes

- **Who:** Alireza
- **Tool / model:** Claude
- **Stage:** experiments, debugging, docs
- **Related commit / PR:** #6

## Our part

- **Run incast experiments.** Incast is one of the conditions in our proposal and the case Homa
  is designed for: several senders sending to one receiver at once.
- **Review the whole project against the proposal before the final runs.** The final comparison
  would be our main result, so anything wrong or missing had to be found first.
- **Fix the measurement before the final runs.** Drop counts were inflated two to three times,
  and runs did not record which code produced them, so the final numbers had to be correct and
  traceable to a commit.
- **Leave the incast drops for a proper investigation.** They were all at the lowest priority,
  and the explanation written at the time did not add up. That became my improvement
  (entry 0009).

## Prompts

1. Run the incast experiments, to test the system when several senders send to the receiver at
   once.
2. Fix the measurement problems before we run the final experiments: count each switch drop
   once, and record the code version in every run.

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

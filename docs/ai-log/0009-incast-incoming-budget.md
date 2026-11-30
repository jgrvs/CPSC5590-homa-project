# 0009: Incast fix: a limit on the receiver's incoming bytes

- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** debugging, extension code, tests, experiments, docs

## Our part

- I chose the incast drops as my improvement. The idea of capping the total granted data came up
  in the review (entry 0007); I asked for a full written plan and went through it step by step.
- Following the plan, the cause was measured before any change to the protocol.
- Before moving on, I asked whether step 1 was really complete, and then for a double check of
  it. Those checks found that the measurement slowed the receiver, that it counted the wrong
  messages as demoted, and that its final peak could be stale.
- When the simplest alternative (granting two messages at a time) won the incast sweep, I
  approved testing the cap and that alternative in three more conditions before choosing.
- I decided to make 40 KB the default, and approved rerunning the final comparison with it.

## Student contribution

I used Claude as a development assistant and reviewed its proposed code, explanations,
tests, and experimental results. I understood how the incoming budget interacts with SRPT,
the starvation guard, unscheduled traffic, and the RTT-sized grant window. I evaluated the
budget values and reduced-overcommitment alternative, requested additional measurement
checks and comparisons outside incast, and selected the 40 KB default based on the results.
Claude proposed and implemented the mechanisms and corrections, including the guard-budget
interaction fix; I understood and evaluated those changes and their remaining costs.

## Prompt summary

After AI suggested limiting aggregate outstanding data, Alireza selected incast drops for
further investigation and requested a written plan. He asked to proceed step by step and
requested repeated checks of the initial measurement before moving on. AI assisted with
instrumentation, the incoming-budget implementation, tests, a sweep of budget values, and
comparison with reduced overcommitment. Alireza requested tests outside incast before
choosing the 40 KB default and the final rerun. The changes and remaining costs are recorded
below; this summary does not claim independent student invention or manual authorship.

## What the AI produced

- The written plan, and code for each step: the incoming-bytes measurement and its plot, the cap
  (`max_incoming`) in `src/homa_lite/receiver.py`, tests (`tests/test_lite_incoming.py`,
  `tests/test_lite_budget.py`), the sweep scripts and their summary, and the docs.

## What worked

- The measurement showed the cause: incoming bytes peaked at 121 to 161 KB per run, demoted
  messages held 50 to 90 KB of it, and the runs received 0.6 to 1.2 MB of duplicate data with no
  link loss.
- A 40 KB cap cut the median drops at priority 0 under incast from 165 to 52, and at 100 ms RTT
  cut switch drops from 1,378 to 11 at the same throughput.
- In the final comparison: incast drops 174 to 59, drops at 100 ms 1,356 to 55, every message
  still delivered.

## What failed or was incomplete

1. **The earlier diagnosis (entry 0007) did not add up**: 80 KB is less than one 140 KB queue.
2. **The first measurement went below zero**, because a sender sends whole packets.
3. **The measurement slowed the receiver** (4.1 of 11.7 µs per grant pass). Found by the check I
   asked for; reduced to 1.3 µs, and repeat runs with and without it overlapped.
4. **The "demoted" number counted too much** (finishing and new messages too): the reported 75 to
   89 KB became 50 to 90 KB once corrected. Found by the double check I asked for.
5. **One test could pass without checking anything, and another assumed the wrong window size.**
   Also found in that double check.
6. **The first cap turned off the starvation guard** (0 bytes granted, against 280 KB without the
   cap). A test caught it.
7. **The simplest alternative won the first sweep.** Overcommit 2 removed the priority-0 drops
   under incast, better than any cap; only the extra conditions showed it fails at 100 ms RTT
   (1,944 drops, medium-message P99 885 ms).
8. **Small tooling mistakes**: an uncommitted file would have marked sweep runs "-dirty", and a
   table header claimed two runs per seed where there was one.

## What we changed

- We measured before changing the protocol, and fixed the measurement until it was cheap and
  counted the right messages.
- Every comparison uses three seeds, and two runs each under incast, because drops for the same
  seed varied a lot (38 and 149 in one setting).
- The cap keeps room for the starvation guard, and is never below the top message's window plus
  `rtt_bytes`, so long paths can still be filled.
- I chose the cap over overcommit 2 because of the 100 ms results, and 40 KB as the default.
- Two limits stay documented: the unscheduled bytes of a burst cannot be held back, and our
  topology cannot show what a small cap costs when a granted sender is busy elsewhere.

# 0009: Incast fix: a limit on the receiver's incoming bytes

- **Who:** Alireza
- **Tool / model:** Claude
- **Stage:** debugging, extension code, tests, experiments, docs
- **Related commit / PR:** #11

## Our part

- **Take the incast drops as my improvement.** Incast was the one area of our proposal that was
  measured but not improved. The drops were all at priority 0, and the earlier explanation (four
  windows of 20 KB, 80 KB in total) could not fill a 140 KB queue, so the real cause was unknown.
- **Measure the cause before changing the protocol.** A fix for the wrong cause would not hold.
  The measurement showed that the receiver limited each message but not the total: messages
  SRPT had pushed out of its top four still held 50 to 90 KB, and duplicate resends added more.
- **Limit the total incoming bytes, in SRPT order.** Capping the total attacks the measured cause
  directly. Granting in SRPT order keeps the shortest message first, and the limit never drops
  below the top message's window plus `rtt_bytes`, so a long path can still be filled.
- **Test the cap and overcommit 2 in other conditions before choosing.** Overcommit 2 won the
  incast sweep, but a change that only helps one case can hurt others. At 100 ms RTT overcommit 2
  made things worse (1,944 drops), while the cap cut drops to 11 at the same throughput.
- **Make 40 KB the default.** It was the best limit under incast (median priority-0 drops 165 to
  52) and changed nothing important without loss. The final comparison was then rerun with it.

## Prompts

1. Before changing the protocol, measure the cause: record the receiver's incoming bytes
   (granted but not yet received) over time during incast, including how much is held by
   messages SRPT has pushed out of its top four, and plot it against the 140 KB queue size.
2. Add a limit on the total incoming bytes: grant in SRPT order until the budget is used, and
   never go below the top message's window plus `rtt_bytes`. Sweep 40, 60, 80 and 120 KB under
   incast, with overcommit 2 as an alternative, three seeds and two runs each.
3. Test both the 40 KB budget and overcommit 2 in the other conditions before we choose: no loss,
   1% loss, and a 100 ms round-trip time, with three seeds each.
4. Make 40 KB the default if the results support it, then move on to Step 6.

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
3. **The measurement slowed the receiver** (4.1 of 11.7 µs per grant pass). Found in a check of
   Step 1; reduced to 1.3 µs, and repeat runs with and without it overlapped.
4. **The "demoted" number counted too much** (finishing and new messages too): the reported 75 to
   89 KB became 50 to 90 KB once corrected. Found in the same check.
5. **One test could pass without checking anything, and another assumed the wrong window size.**
   Also found in that check.
6. **The first cap turned off the starvation guard** (0 bytes granted, against 280 KB without the
   cap). A test caught it.
7. **The simplest alternative won the first sweep.** Overcommit 2 removed the priority-0 drops
   under incast, better than any cap; only the extra conditions showed it fails at 100 ms RTT
   (1,944 drops, medium-message P99 885 ms).
8. **Small tooling mistakes**: an uncommitted file would have marked sweep runs "-dirty", and a
   table header claimed two runs per seed where there was one.

## What we changed

- The measurement was fixed until it was cheap and counted the right messages.
- Every comparison uses three seeds, and two runs each under incast, because drops for the same
  seed varied a lot (38 and 149 in one setting).
- The cap keeps room for the starvation guard, and is never below the top message's window plus
  `rtt_bytes`, so long paths can still be filled.
- Two limits stay documented: the unscheduled bytes of a burst cannot be held back, and our
  topology cannot show what a small cap costs when a granted sender is busy elsewhere.

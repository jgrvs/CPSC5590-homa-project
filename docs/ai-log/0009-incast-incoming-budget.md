# 0009: Incast fix: a limit on the receiver's incoming bytes

- **Date:** 2026-11-27 to 2026-11-29
- **Who:** Alireza
- **Tool / model:** Claude Code (Opus 5.5)
- **Stage:** debugging, baseline code, tests, docs
- **Related commit / PR:** #11

## Prompt

The idea came from the AI's review of the project (entry 0007): incast drops were still open, and
it suggested capping the total granted data across all messages. I chose this as my improvement
and asked for a plan first:

> put everything i need to do in an md file as in instruction and explanation for me

Then, one step at a time:

> create the branch and start step 1

> before going to step 2, is step 1 done perfectly or we need to do anything else? like fixing anything?

> first double check everything about step 1

> Yes, start them

(steps 2 and 3, the setting and the cap), then the sweep ("Yes, run it"), the extra conditions
("Yes, test both"), and making 40 KB the default.

## What the AI produced

- A step-by-step plan: measure the cause first, then the setting, the cap, tests, a sweep with an
  alternative, a check of the other conditions, and the write-up.
- A measurement in the receiver: the bytes granted (or sent unscheduled) but not yet received,
  summed over all messages, and the part held by demoted messages. Peaks go to
  `receiver_stats.json` and a time series to `receiver_incoming.csv`;
  `experiments/plot_incoming.py` plots it. Tests in `tests/test_lite_incoming.py`.
- The cap, `max_incoming`, in `src/homa_lite/receiver.py`: grants in SRPT order until the budget
  is used, never below the top message's window plus `rtt_bytes`. Tests in
  `tests/test_lite_budget.py`.
- `experiments/run_budget_sweep.sh` (incast, 4 cap values and 2 alternatives, 3 seeds × 2 runs),
  `experiments/run_budget_conditions.sh` (no loss, 1% loss, 100 ms RTT) and
  `experiments/budget_report.py` (tables and a per-seed figure).
- The "homa_lite: incoming budget" section in `docs/design.md`, and the updated final comparison.

## What worked

- The measurement showed the cause. The total of granted but unreceived bytes peaked at 121 to
  161 KB per run, and demoted messages held 50 to 90 KB of it. The runs also received 0.6 to
  1.2 MB of duplicate data with no link loss.
- A 40 KB cap cut the median drops at priority 0 under incast from 165 to 52, made bursts about
  11% faster and halved the small-message P99. At 100 ms RTT it cut switch drops from 1,378 to 11
  per run at the same throughput.
- In the final comparison, compared with homa_lite before the cap: incast drops 174 to 59, drops
  at 100 ms RTT 1,356 to 55, and every message still delivered.

## What failed or was incomplete

1. **The earlier diagnosis did not add up.** The AI's explanation in `docs/design.md` (entry 0007)
   was four granted windows of 20 KB. That is 80 KB, less than one 100-packet queue (140 KB), so
   it could not be the whole cause. The measurement found the demoted messages and the duplicate
   resends.
2. **The first measurement went below zero.** A sender sends whole packets, so a message can
   receive a little more than it was granted. The plot showed the line dipping under zero. Each
   message now counts from zero up, with a test.
3. **The measurement slowed the receiver.** It sorted the messages again on every packet, which
   took 4.1 of 11.7 µs per grant pass, and drops looked higher with it on. It was changed to reuse
   SRPT's own choice (1.3 µs), and repeat runs with and without it overlapped.
4. **The "outside the top 4" number counted too much.** It also included messages that were fully
   granted and finishing, and new messages still receiving unscheduled bytes. The AI had reported
   75 to 89 KB held by demoted messages; with the corrected definition it was 50 to 90 KB per run,
   with lower values in two seeds. Found when I asked for a double check of step 1.
5. **One test could pass without checking anything**, and another assumed the wrong window size.
   Both were found and fixed during the double check.
6. **The first cap turned off the starvation guard.** SRPT used the whole budget on every pass,
   so the guard never got a turn: 0 bytes granted in a test where it granted 280 KB without the
   cap. A test caught it. SRPT now keeps room for the guard when it is owed a grant.
7. **The simplest alternative won the first sweep.** Granting two messages at a time
   (overcommit 2) removed the priority-0 drops under incast completely, better than any cap. We
   only chose the cap after testing both in three more conditions: at 100 ms RTT overcommit 2 made
   things worse (1,944 drops, medium-message P99 885 ms) while the cap cut drops to 11.
8. **Small tooling mistakes.** A new, uncommitted file would have marked every sweep run as
   "-dirty", so it was kept out of the repo until the runs finished. The summary script's table
   header claimed "3 seeds × 2 runs" even for tables with one run per seed.

## What we changed

- We measured before changing the protocol, and changed the measurement until it was cheap and
  counted the right thing.
- Every comparison uses three seeds, and two runs each under incast, because drops for the same
  seed varied a lot (38 and 149 in one setting).
- I asked to test the cap and overcommit 2 outside incast before choosing, which showed that
  overcommit 2 fails on a long path. Then I made 40 KB the default.
- Two limits stay documented: the receiver cannot hold back the unscheduled bytes of a burst,
  and because each sender in our topology talks to only one receiver, our runs cannot show what a
  small cap costs when a granted sender is busy elsewhere.

# 0008: Final comparison: lost messages in P99, 72 runs

- **Who:** Alireza
- **Tool / model:** Claude
- **Stage:** experiments, analysis, tests, debugging, docs
- **Related commit / PR:** #7

## Our part

- **Count undelivered messages in P99.** Josiah pointed out that P99 ignored lost messages; we
  agreed I would change it. A transport should not look faster by losing its slowest messages:
  at 3% loss the baseline's small-message P99 was 11 ms while some of its small messages never
  arrived.
- **Keep the old P99 next to the new one.** Showing both makes the difference visible instead of
  silently changing the numbers.
- **Use three seeds and report the median and range.** netem's loss is random and TCP's
  percentiles vary widely between runs, so a single run per condition could mislead.
- **Discard the results of the overlapping batches and rerun everything.** Two batches had
  written into the same folders, so none of those results could be trusted.

## Prompts

1. Our P99 counts only delivered messages, so a transport that loses messages looks better than
   it is. In `experiments/analyze.py`, add a second P99 per message-size bin that counts every
   sent message: compare the sender logs with the receiver log, treat each undelivered message
   as infinitely late, and show "lost" when the 99th percentile falls on one. Keep the old P99
   next to it, and add a test where 1 of 100 messages is lost.
2. Run every transport in every condition with three seeds, and report the median and range, so
   no result rests on a single run.
3. Before merging, check every change and every number in the pull request. Fix anything wrong,
   then ask me before merging.

## What the AI produced

- "P99 all" in `analyze.py`, counting a lost message as infinitely late.
- `experiments/run_final.sh` (6 conditions × 4 transports × 3 seeds) and
  `experiments/final_report.py` (medians, ranges, tables, figures).
- The results section in `docs/design.md` and the README.

## What worked

- The new P99 showed what the old one hid: under loss the baseline's small-message P99 falls on a
  lost message.
- homa_lite delivered every message in all 18 of its runs.

## What failed or was incomplete

1. **The TCP measurement app lost messages.** A run showed TCP delivering 822 of 823, with the
   missing one marked "sent". A socket timeout in the middle of a message threw away the bytes
   already read, which made the comparison unfair to TCP.
2. **Two batches of experiments ran at the same time.** A batch meant to be stopped kept running,
   corrupted the result files, and left only 17 of 72 runs finished.
3. **The first figures were hard to read**: overlapping labels, a legend over the bars, whiskers
   off the plot, and a 0 to 100% axis that hid 1 to 3% losses.
4. **The write-up had small errors**, found in a check before merging: one drop count mixed two
   numbers, and one throughput was rounded differently from its table.

## What we changed

- The TCP receiver keeps a partial message and keeps waiting; four tests cover it. After the fix
  TCP per message delivered every message in all 18 runs.
- All mixed results were discarded, `run_final.sh` refuses to start a second batch, and all 72
  runs were redone from one commit. The homa_lite runs were rerun later with the incoming budget
  (entry 0009).
- The figures were redrawn and the write-up corrected before merging.

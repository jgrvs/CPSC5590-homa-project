# 0008: Final comparison: lost messages in P99, 72 runs

- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** tests, debugging, docs

## Our part

- Josiah pointed out that P99 ignored lost messages; we agreed I would count them as timeouts in
  the final comparison.
- I approved running every transport in every condition with three seeds, so no result rests on
  a single run.
- I asked for the figures to be redrawn until they were clean, and for every number in the
  write-up to be checked before merging.

## Student contribution

I reviewed and understood the evaluation code and why computing P99 only over delivered
messages could hide failures. I evaluated the updated metric, generated tables, figures,
and comparisons across conditions and seeds. I requested checks of the results and
understood the TCP measurement and overlapping-batch issues. Claude assisted with the
implementation and analysis; I evaluated the corrected comparison and its limitations.

## Prompt summary

Requested that the evaluation include undelivered messages in P99 and compare all transports
across the final condition and seed matrix. Josiah had identified the delivered-only P99
problem. AI assisted with the metric change, experiment scripts, analysis, tables, and
figures. TCP framing errors and overlapping experiment batches were investigated and
corrected; affected results were discarded and the comparison rerun.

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
4. **The write-up had small errors**, found in the check I asked for before merging: one drop
   count mixed two numbers, and one throughput was rounded differently from its table.

## What we changed

- The TCP receiver keeps a partial message and keeps waiting; four tests cover it. After the fix
  TCP per message delivered every message in all 18 runs.
- All mixed results were discarded, `run_final.sh` refuses to start a second batch, and all 72
  runs were redone from one commit.
- The figures were redrawn and the write-up corrected before merging.

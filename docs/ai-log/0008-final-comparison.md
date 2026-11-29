# 0008: Final comparison: lost messages in P99, 72 runs

- **Date:** 2026-11-26 to 2026-11-27
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** tests, debugging, docs

## Student contribution

I reviewed and understood the evaluation code and why computing P99 only over delivered
messages could hide failures. I evaluated the updated metric, generated tables, figures,
and comparisons across conditions and seeds. I requested checks of the results and
understood the TCP measurement and overlapping-batch issues. Claude assisted with the
implementation and analysis; I evaluated the corrected comparison and its limitations.

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Requested that the evaluation include undelivered messages in P99 and compare all transports
across the final condition and seed matrix. Josiah had identified the delivered-only P99
problem. AI assisted with the metric change, experiment scripts, analysis, tables, and
figures. TCP framing errors and overlapping experiment batches were investigated and
corrected; affected results were discarded and the comparison rerun.

## What the AI produced

- `analyze.py`: a "P99 all" that counts every message sent and treats a message that never
  arrived as infinitely late ("lost"). The old P99 over delivered messages is still shown.
- `experiments/run_final.sh`: 6 conditions × 4 transports × 3 seeds = 72 runs.
- `experiments/final_report.py`: median, minimum and maximum over seeds, tables, CSV and figures.
- The results write-up in `docs/design.md` ("Final comparison") and the README.

## What worked

- The new P99 exposed what the old one hid: under 1% and 3% loss the baseline's small-message
  P99 is "lost", while the old P99 looked normal.
- `homa_lite` delivered every message in all 18 of its runs; at 100 ms RTT it reached 6.83 Mbit/s
  (baseline 3.25) with the lowest large-message P99 of the four transports.

## What failed or was incomplete

1. **A bug in the TCP measurement app lost messages.** A first run showed TCP per-message
   delivering 822 of 823, with the missing message marked "sent" by the sender. In `tcp_app.py`,
   the receiver socket has a 1 s timeout; when it fired in the middle of a message, the bytes
   already read were thrown away. This made the comparison unfair to TCP.
2. **Two batches of experiments ran at the same time.** A batch that was supposed to be stopped
   kept running alongside the new one for about 40 minutes. They shared the machine and wrote into
   the same folders: result files were corrupted (JSON errors) and only 17 of 72 runs finished.
   Found from the errors in the batch log and from runs being "skipped" that this batch had not
   done.
3. **The first figures were hard to read.** The legend covered bars, condition names overlapped,
   the large-message axis showed a single tick label, whiskers for lost runs ran off the plot, and
   the "delivered" chart on a 0 to 100% axis hid the baseline's 1 to 3% losses.
4. **The write-up had small errors**, found in a check before merging: one sentence mixed two
   drop counts (1,253 at priority 0 presented as the run's total of 1,269), and one throughput
   was rounded differently from the table.

## What we changed

- `read_exact` keeps the partial message and keeps waiting; it only gives up when the run ends.
  Four tests in `tests/test_tcp_app.py`; after the fix, TCP per-message delivered every message
  in all 18 runs.
- All results from the mixed batches were discarded, `run_final.sh` now refuses to start while
  another batch uses the same folder, and all 72 runs were redone from one commit (`4b559dc`).
- The figures were redrawn: time axes in ms and s, a labelled "lost (timed out)" line, whiskers
  that stop at it, and a "messages lost (%)" chart instead of "delivered". They are saved as PDF
  for the report.
- The write-up was corrected before merging; every number in it was checked against the
  generated tables.

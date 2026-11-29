# Computed unscheduled cutoffs: results

`homa_lite`, `--auto-cutoffs` off vs on, seeds 1–3, 20 s per run. Off: fdaa9c3; on: fdaa9c3. Raw rows: [runs.csv](runs.csv).

How the runs were made (from the repo root, on the branch's commit):

```
# off                                                  # on: add --auto-cutoffs
run_experiment.py --transport homa_lite --seed K --out results/branches/computed-cutoffs/off/base/homa_lite/seedK
run_experiment.py --transport homa_lite --senders 8 --rate 5 --incast-every 2 --seed K \
    --out results/branches/computed-cutoffs/off/incast8/homa_lite/seedK
final_report.py results/branches/computed-cutoffs/{off,on}
```

## Cutoffs used and latency by size

P50 / P99 in ms, median over seeds. The 1.4–15 KB bin is the one whose unscheduled level changes most; `final_report.py` does not report it, so it is computed here from `receiver.jsonl`.

| Condition | Cutoffs | Cutoffs used | ≤1.4 KB | 1.4–15 KB | 15–100 KB |
|---|---|---|---|---|---|
| No loss | fixed | 1400, 5600, 15000 | 2.7 / 7.6 | 4.4 / 21.7 | 34.4 / 97.9 |
| No loss | computed | 3140, 15433, 126733 | 2.7 / 4.1 | 4.5 / 21.8 | 34.2 / 99.3 |
| Incast, 8 senders | fixed | 1400, 5600, 15000 | 2.8 / 25.2 | 4.7 / 43.3 | 160.3 / 616.1 |
| Incast, 8 senders | computed | 7253, 44813, 50000 | 2.8 / 25.3 | 4.7 / 48.3 | 171.8 / 733.4 |

The computed cutoffs differ per seed and condition (they come from each run's own schedule); seed 1's are shown.

## Standard summary (final_report.py)

Median over seeds, range (min–max) in parentheses; P99 counts lost messages as timeouts.

### No loss, 4 ms RTT (seeds 1, 2, 3)

| Auto cutoffs | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| off | 100.0% | 2.7 ms (2.6 ms–2.8 ms) | 7.4 ms (3.7 ms–11 ms) | 87 ms (62 ms–122 ms) | 2.6 s (2.6 s–9.0 s) | 6.16 (4.04–6.92) | 6.88 (6.68–7.72) | 0 (0–282) |
| on | 100.0% | 2.7 ms (2.7 ms–2.8 ms) | 4.1 ms (3.6 ms–11 ms) | 87 ms (66 ms–127 ms) | 2.6 s (2.6 s–9.2 s) | 6.11 (3.75–7.00) | 6.88 (6.68–7.72) | 0 (0–290) |

### Incast, 8 senders (seeds 1, 2, 3)

| Auto cutoffs | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops | Burst time P50 |
|---|---|---|---|---|---|---|---|---|---|
| off | 100.0% | 2.8 ms (2.8 ms–3.0 ms) | 27 ms (19 ms–28 ms) | 614 ms (556 ms–762 ms) | 3.9 s (3.5 s–10.4 s) | 3.62 (1.80–4.13) | 7.93 (7.64–8.48) | 215 (116–1438) | 532 ms (482 ms–721 ms) |
| on | 100.0% | 2.8 ms (2.8 ms–3.0 ms) | 27 ms (22 ms–28 ms) | 732 ms (573 ms–778 ms) | 4.0 s (3.5 s–11.3 s) | 3.64 (1.74–4.53) | 7.93 (7.64–8.35) | 138 (71–1148) | 546 ms (456 ms–632 ms) |


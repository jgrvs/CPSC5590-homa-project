Runs: 9; code version(s): d402586

Median over all runs of a setting (the Runs column), range (min–max) in parentheses.
P99 counts lost messages as timeouts. Small ≤ 1.4 KB, medium 15–100 KB, large > 100 KB.

| Setting | Runs | Drops, priority 0 | Drops, all | Duplicates, KB | Peak incoming, KB | Burst time P50 | Small P99 | Medium P99 | Large P99 | Throughput | Delivered |
|---|---|---|---|---|---|---|---|---|---|---|---|
| no budget | 3 | 0 (0–309) | 0 (0–324) | 293 (213–911) | 64 (64–107) | - (-–-) | 9.0 ms (5.5 ms–11 ms) | 107 ms (84 ms–164 ms) | 2.6 s (2.5 s–8.6 s) | 6.88 (6.68–7.72) | 100.0% |
| budget 40 KB | 3 | 0 (0–270) | 0 (0–362) | 293 (192–602) | 49 (47–82) | - (-–-) | 9.2 ms (4.3 ms–12 ms) | 92 ms (82 ms–100 ms) | 2.6 s (2.4 s–9.1 s) | 6.88 (6.68–7.71) | 100.0% |
| overcommit 2 | 3 | 0 (0–65) | 0 (0–69) | 325 (217–883) | 67 (57–67) | - (-–-) | 7.2 ms (5.7 ms–12 ms) | 101 ms (67 ms–157 ms) | 2.6 s (2.6 s–8.5 s) | 6.88 (6.68–7.72) | 100.0% |

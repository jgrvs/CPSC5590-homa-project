Runs: 9; code version(s): d402586

Median over all runs of a setting (the Runs column), range (min–max) in parentheses.
P99 counts lost messages as timeouts. Small ≤ 1.4 KB, medium 15–100 KB, large > 100 KB.

| Setting | Runs | Drops, priority 0 | Drops, all | Duplicates, KB | Peak incoming, KB | Burst time P50 | Small P99 | Medium P99 | Large P99 | Throughput | Delivered |
|---|---|---|---|---|---|---|---|---|---|---|---|
| no budget | 3 | 360 (293–711) | 1378 (1186–3154) | 1560 (932–1914) | 582 (440–856) | - (-–-) | 145 ms (131 ms–147 ms) | 633 ms (408 ms–726 ms) | 3.5 s (3.5 s–11.2 s) | 6.83 (6.63–7.66) | 100.0% |
| budget 40 KB | 3 | 11 (0–77) | 11 (0–175) | 636 (539–1487) | 158 (156–159) | - (-–-) | 95 ms (62 ms–96 ms) | 307 ms (283 ms–313 ms) | 3.8 s (3.0 s–13.0 s) | 6.83 (6.63–7.66) | 100.0% |
| overcommit 2 | 3 | 568 (63–576) | 1944 (1175–2927) | 1375 (1064–1859) | 463 (455–687) | - (-–-) | 152 ms (132 ms–157 ms) | 885 ms (703 ms–1.2 s) | 4.8 s (3.9 s–11.2 s) | 6.83 (6.63–7.67) | 100.0% |

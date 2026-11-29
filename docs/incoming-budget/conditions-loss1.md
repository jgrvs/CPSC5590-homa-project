Runs: 9; code version(s): d402586

Median over all runs of a setting (the Runs column), range (min–max) in parentheses.
P99 counts lost messages as timeouts. Small ≤ 1.4 KB, medium 15–100 KB, large > 100 KB.

| Setting | Runs | Drops, priority 0 | Drops, all | Duplicates, KB | Peak incoming, KB | Burst time P50 | Small P99 | Medium P99 | Large P99 | Throughput | Delivered |
|---|---|---|---|---|---|---|---|---|---|---|---|
| no budget | 3 | 64 (61–371) | 125 (120–599) | 287 (174–665) | 79 (59–213) | - (-–-) | 57 ms (11 ms–307 ms) | 241 ms (234 ms–310 ms) | 2.5 s (2.5 s–9.2 s) | 6.88 (6.68–7.59) | 100.0% |
| budget 40 KB | 3 | 74 (73–338) | 146 (129–450) | 298 (186–693) | 49 (47–103) | - (-–-) | 12 ms (8.6 ms–14 ms) | 245 ms (237 ms–249 ms) | 2.9 s (2.7 s–9.1 s) | 6.88 (6.68–7.64) | 100.0% |
| overcommit 2 | 3 | 63 (54–76) | 129 (113–201) | 231 (175–791) | 72 (60–75) | - (-–-) | 47 ms (12 ms–105 ms) | 243 ms (235 ms–278 ms) | 2.7 s (2.5 s–9.2 s) | 6.81 (6.61–7.64) | 100.0% |

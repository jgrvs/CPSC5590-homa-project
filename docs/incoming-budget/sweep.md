Runs: 42; code version(s): 3384795

Median over all runs of a setting (the Runs column), range (min–max) in parentheses.
P99 counts lost messages as timeouts. Small ≤ 1.4 KB, medium 15–100 KB, large > 100 KB.

| Setting | Runs | Drops, priority 0 | Drops, all | Duplicates, KB | Peak incoming, KB | Burst time P50 | Small P99 | Medium P99 | Large P99 | Throughput | Delivered |
|---|---|---|---|---|---|---|---|---|---|---|---|
| no budget | 6 | 165 (79–1463) | 165 (79–1634) | 828 (734–1247) | 147 (117–180) | 532 ms (508 ms–707 ms) | 20 ms (17 ms–31 ms) | 742 ms (644 ms–773 ms) | 4.0 s (3.4 s–11.9 s) | 7.91 (7.63–8.43) | 100.0% |
| budget 40 KB | 6 | 52 (18–743) | 52 (18–743) | 678 (613–1077) | 124 (96–147) | 474 ms (463 ms–586 ms) | 11 ms (9.2 ms–13 ms) | 533 ms (498 ms–730 ms) | 4.0 s (3.5 s–12.2 s) | 7.82 (7.61–7.91) | 100.0% |
| budget 60 KB | 6 | 102 (32–1148) | 102 (32–1251) | 688 (594–1106) | 97 (75–179) | 499 ms (456 ms–595 ms) | 14 ms (11 ms–17 ms) | 574 ms (549 ms–753 ms) | 4.2 s (3.5 s–11.0 s) | 7.91 (7.61–8.14) | 100.0% |
| budget 80 KB | 6 | 168 (38–1269) | 168 (38–1320) | 817 (685–1282) | 111 (90–147) | 542 ms (481 ms–748 ms) | 17 ms (14 ms–21 ms) | 627 ms (569 ms–826 ms) | 4.4 s (3.9 s–11.2 s) | 7.91 (7.62–8.36) | 100.0% |
| budget 120 KB | 6 | 214 (128–1391) | 214 (128–1512) | 860 (655–1151) | 132 (117–147) | 554 ms (489 ms–729 ms) | 20 ms (17 ms–23 ms) | 719 ms (592 ms–784 ms) | 4.2 s (3.6 s–11.7 s) | 7.91 (7.58–8.41) | 100.0% |
| overcommit 2 | 6 | 0 | 0 (0–42) | 764 (703–1375) | 140 (107–153) | 470 ms (465 ms–520 ms) | 15 ms (13 ms–18 ms) | 509 ms (473 ms–585 ms) | 3.8 s (3.3 s–13.0 s) | 7.92 (7.63–8.12) | 100.0% |
| computed cutoffs | 6 | 209 (87–1425) | 209 (87–1454) | 806 (725–1253) | 147 (120–154) | 553 ms (489 ms–745 ms) | 25 ms (21 ms–27 ms) | 705 ms (569 ms–780 ms) | 4.4 s (4.0 s–12.0 s) | 7.88 (7.60–8.06) | 100.0% |

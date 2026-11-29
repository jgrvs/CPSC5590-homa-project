# Fast resend: results

`homa_lite`, fast resend off (`--homa-config gap_timer=0,fast_resend=0`) vs on (defaults), seeds 1–3, 20 s per run. Off: ea85142; on: a02980c. Off runs were made at the commit before the RTT scaling, which does not change behavior with both tiers off. Raw rows: [runs.csv](runs.csv).

How the runs were made (from the repo root, on the branch's commit):

```
# conditions: base "" | loss1 "--loss 1" | loss3 "--loss 3" | rtt100_loss1 "--delay 25ms --loss 1"
run_experiment.py --transport homa_lite <condition> --seed K \
    [--homa-config gap_timer=0,fast_resend=0] --out results/branches/fast-resend/<off|on>/<condition>/homa_lite/seedK
final_report.py results/branches/fast-resend/{off,on}
```

## Latency by size, pooled over seeds

Mean and median in ms, all three seeds' messages pooled. Reported instead of P99: netem's loss is not seeded, and with three seeds a P99 over ~46 medium messages per run is a single message, so it moves by hundreds of ms between identical configurations.

| Condition | Size | n | Off mean / P50 | On mean / P50 | Mean change |
|---|---|---|---|---|---|
| No loss | 1.4–15 KB | 437 | 7 / 5 | 7 / 5 | +2% |
| No loss | 15–100 KB | 137 | 38 / 34 | 43 / 35 | +14% |
| No loss | >100 KB | 118 | 1069 / 499 | 1091 / 502 | +2% |
| 1% loss | 1.4–15 KB | 437 | 11 / 5 | 13 / 5 | +14% |
| 1% loss | 15–100 KB | 137 | 86 / 37 | 65 / 36 | -25% |
| 1% loss | >100 KB | 118 | 1318 / 774 | 1167 / 579 | -11% |
| 3% loss | 1.4–15 KB | 437 | 28 / 5 | 29 / 5 | +3% |
| 3% loss | 15–100 KB | 137 | 145 / 58 | 115 / 47 | -21% |
| 3% loss | >100 KB | 118 | 1690 / 958 | 1484 / 881 | -12% |
| 100 ms RTT, 1% loss | 1.4–15 KB | 437 | 77 / 53 | 77 / 53 | -0% |
| 100 ms RTT, 1% loss | 15–100 KB | 137 | 282 / 224 | 272 / 217 | -4% |
| 100 ms RTT, 1% loss | >100 KB | 118 | 1894 / 1130 | 1813 / 1001 | -4% |

## RESENDs and duplicates

Summed over the three seeds. Duplicate packets are DATA packets the receiver already had, as a share of all packets it received: the cost of retransmitting too early. The baseline's own resend timer produces them too, so they are not zero with fast resend off.

| Condition | Arm | Tier-1 RESENDs | Tier-2 RESENDs | Duplicate packets |
|---|---|---|---|---|
| No loss | off | 0 | 0 | 2.3% |
| No loss | on | 2 | 58 | 2.4% |
| 1% loss | off | 0 | 0 | 2.2% |
| 1% loss | on | 45 | 424 | 1.9% |
| 3% loss | off | 0 | 0 | 2.2% |
| 3% loss | on | 166 | 1057 | 3.0% |
| 100 ms RTT, 1% loss | off | 0 | 0 | 7.6% |
| 100 ms RTT, 1% loss | on | 32 | 284 | 6.8% |
| 100 ms RTT, 1% loss | on, fixed 200 ms tier 1 (ea85142) | 497 | 12 | 8.8% |

The last row is the first version, whose tier 1 waited a fixed `resend_interval` (200 ms). At 100 ms RTT it re-requested data still queued behind the RTT-sized grant window, and made that condition worse (15–100 KB mean +10%, >100 KB mean +6% against off). Scaling tier 1 with the measured RTT fixed it.

## Standard summary (final_report.py)

Median over seeds, range (min–max) in parentheses; P99 counts lost messages as timeouts. See above for why the P99 columns are noisy here.

### No loss, 4 ms RTT (seeds 1, 2, 3)

| Fast resend | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| off | 100.0% | 2.7 ms (2.7 ms–2.9 ms) | 7.5 ms (3.6 ms–12 ms) | 87 ms (71 ms–96 ms) | 2.6 s (2.6 s–9.1 s) | 6.14 (4.04–6.95) | 6.88 (6.68–7.72) | 0 (0–368) |
| on | 100.0% | 2.7 ms (2.6 ms–2.9 ms) | 6.2 ms (4.0 ms–12 ms) | 96 ms (79 ms–270 ms) | 2.6 s (2.4 s–9.3 s) | 6.16 (4.03–7.00) | 6.88 (6.68–7.72) | 0 (0–467) |

### 1% loss (seeds 1, 2, 3)

| Fast resend | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| off | 100.0% | 2.7 ms (2.6 ms–2.8 ms) | 18 ms (11 ms–106 ms) | 348 ms (253 ms–362 ms) | 3.3 s (2.4 s–9.4 s) | 3.40 (3.05–3.66) | 6.68 (6.54–7.57) | 148 (138–331) |
| on | 100.0% | 2.7 ms (2.7 ms–2.9 ms) | 307 ms (47 ms–307 ms) | 249 ms (240 ms–281 ms) | 3.3 s (2.7 s–10.1 s) | 4.67 (3.68–5.20) | 6.88 (6.68–7.64) | 149 (146–544) |

### 3% loss (seeds 1, 2, 3)

| Fast resend | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| off | 100.0% | 2.7 ms (2.7 ms–2.9 ms) | 308 ms (308 ms–308 ms) | 446 ms (434 ms–448 ms) | 4.7 s (4.1 s–10.9 s) | 2.74 (2.11–2.82) | 6.67 (6.42–7.28) | 413 (397–508) |
| on | 100.0% | 2.8 ms (2.7 ms–2.9 ms) | 308 ms (308 ms–310 ms) | 453 ms (439 ms–536 ms) | 3.7 s (2.8 s–10.5 s) | 3.13 (2.45–3.80) | 6.81 (6.51–7.64) | 416 (398–610) |

### 100 ms RTT and 1% loss (seeds 1, 2, 3)

| Fast resend | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| off | 100.0% | 51 ms (51 ms–51 ms) | 451 ms (451 ms–452 ms) | 686 ms (579 ms–689 ms) | 3.5 s (3.2 s–13.0 s) | 2.10 (1.80–2.34) | 6.74 (6.54–7.44) | 1598 (747–2944) |
| on | 100.0% | 51 ms (51 ms–51 ms) | 451 ms (186 ms–451 ms) | 586 ms (579 ms–728 ms) | 3.7 s (3.7 s–12.3 s) | 1.92 (1.86–2.23) | 6.74 (6.53–7.63) | 1493 (1236–2605) |


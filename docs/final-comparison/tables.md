Runs: 72; code version(s): 4b559dc

Median over seeds, with the range (min–max) in parentheses. P99 counts lost messages as
timeouts ("lost" when the percentile falls on one). Small ≤ 1.4 KB, medium 15–100 KB,
large > 100 KB.

### No loss, 4 ms RTT (seeds 1, 2, 3)

| Transport | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| TCP (stream) | 100.0% | 70 ms (69 ms–161 ms) | 1.4 s (1.3 s–6.4 s) | 1.4 s (980 ms–6.4 s) | 2.1 s (1.7 s–7.1 s) | 4.18 (2.25–5.40) | 6.88 (6.68–7.72) | 39 (36–185) |
| TCP (per message) | 100.0% | 175 ms (160 ms–271 ms) | 1.2 s (1.2 s–2.3 s) | 1.4 s (779 ms–1.7 s) | 1.9 s (1.8 s–8.0 s) | 3.38 (1.27–3.80) | 6.88 (6.67–7.71) | 147 (123–678) |
| Mini-Homa baseline | 100.0% (99.9%–100.0%) | 3.4 ms (3.3 ms–3.4 ms) | 9.0 ms (6.0 ms–12 ms) | 87 ms (58 ms–216 ms) | 2.7 s (2.6 s–lost) | 6.33 (5.02–7.00) | 6.88 (6.67–7.39) | 0 (0–335) |
| homa_lite | 100.0% | 3.4 ms (3.4 ms–3.5 ms) | 6.3 ms (6.2 ms–10 ms) | 225 ms (66 ms–358 ms) | 2.6 s (2.5 s–8.8 s) | 6.01 (4.28–6.71) | 6.88 (6.67–7.71) | 0 (0–374) |

### 1% loss (seeds 1, 2, 3)

| Transport | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| TCP (stream) | 100.0% | 30 ms (24 ms–1.3 s) | 1.9 s (1.4 s–9.7 s) | 1.7 s (1.2 s–9.2 s) | 2.3 s (1.9 s–9.1 s) | 4.24 (1.93–4.87) | 6.67 (5.62–6.87) | 69 (63–109) |
| TCP (per message) | 100.0% | 121 ms (114 ms–222 ms) | 1.2 s (1.2 s–2.3 s) | 1.4 s (1.3 s–2.0 s) | 2.2 s (2.2 s–7.9 s) | 3.79 (1.34–4.28) | 6.78 (6.67–7.66) | 220 (197–530) |
| Mini-Homa baseline | 99.0% (98.9%–99.5%) | 3.3 ms (3.3 ms–3.5 ms) | lost (7.1 ms–lost) | 266 ms (254 ms–278 ms) | 3.6 s (3.0 s–lost) | 3.88 (2.94–4.01) | 6.81 (6.61–6.88) | 146 (119–306) |
| homa_lite | 100.0% | 3.4 ms (3.4 ms–3.5 ms) | 96 ms (8.7 ms–153 ms) | 266 ms (261 ms–376 ms) | 3.2 s (2.9 s–9.1 s) | 3.35 (2.59–3.56) | 6.81 (6.61–7.63) | 147 (94–385) |

### 3% loss (seeds 1, 2, 3)

| Transport | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| TCP (stream) | 100.0% | 14 ms (14 ms–137 ms) | 1.9 s (1.3 s–5.3 s) | 1.9 s (1.1 s–4.8 s) | 2.4 s (1.9 s–5.7 s) | 4.23 (2.57–4.46) | 6.88 (6.67–7.71) | 219 (196–237) |
| TCP (per message) | 100.0% | 117 ms (79 ms–222 ms) | 1.3 s (1.2 s–2.3 s) | 1.3 s (1.3 s–1.7 s) | 3.5 s (2.6 s–9.0 s) | 3.28 (1.38–3.29) | 6.67 (6.50–7.30) | 343 (343–660) |
| Mini-Homa baseline | 97.6% (97.1%–98.1%) | 3.3 ms (3.3 ms–3.4 ms) | lost | 464 ms (347 ms–553 ms) | 5.6 s (4.6 s–lost) | 2.61 (2.19–2.64) | 6.67 (6.58–6.78) | 427 (373–443) |
| homa_lite | 100.0% | 3.4 ms (3.4 ms–3.5 ms) | 309 ms (308 ms–310 ms) | 464 ms (453 ms–480 ms) | 4.7 s (4.6 s–10.4 s) | 1.95 (1.92–2.30) | 6.79 (6.54–7.47) | 440 (390–519) |

### Incast, 8 senders (seeds 1, 2, 3)

| Transport | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops | Burst time P50 |
|---|---|---|---|---|---|---|---|---|---|
| TCP (stream) | 100.0% | 93 ms (90 ms–559 ms) | 1.7 s (1.5 s–6.3 s) | 1.7 s (1.4 s–5.8 s) | 2.3 s (2.0 s–6.7 s) | 3.23 (1.13–3.40) | 7.95 (7.63–9.12) | 119 (102–166) | 1.4 s (727 ms–4.0 s) |
| TCP (per message) | 100.0% | 188 ms (184 ms–279 ms) | 1.3 s (1.3 s–2.3 s) | 2.7 s (1.9 s–3.0 s) | 3.3 s (2.4 s–10.8 s) | 3.07 (0.87–3.23) | 7.81 (7.63–9.03) | 440 (313–1358) | 1.3 s (803 ms–3.0 s) |
| Mini-Homa baseline | 100.0% (99.7%–100.0%) | 3.4 ms (3.4 ms–3.5 ms) | 18 ms (16 ms–23 ms) | 674 ms (539 ms–696 ms) | 4.5 s (4.2 s–lost) | 3.71 (3.50–4.62) | 7.93 (7.63–8.29) | 95 (45–806) | 484 ms (425 ms–566 ms) |
| homa_lite | 100.0% | 3.5 ms (3.5 ms–3.6 ms) | 22 ms (15 ms–28 ms) | 719 ms (677 ms–773 ms) | 3.9 s (3.6 s–10.7 s) | 3.45 (1.89–4.40) | 7.92 (7.63–8.45) | 158 (62–1269) | 506 ms (487 ms–739 ms) |

### 100 ms RTT (seeds 1, 2, 3)

| Transport | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| TCP (stream) | 100.0% | 137 ms (90 ms–244 ms) | 4.9 s (3.4 s–6.6 s) | 3.7 s (2.4 s–6.7 s) | 5.2 s (3.8 s–7.2 s) | 2.69 (2.05–3.42) | 6.86 (6.56–7.51) | 94 (81–115) |
| TCP (per message) | 100.0% | 209 ms (187 ms–317 ms) | 1.8 s (1.5 s–1.8 s) | 1.6 s (1.1 s–2.8 s) | 5.2 s (4.9 s–9.5 s) | 1.90 (1.34–2.36) | 6.76 (6.56–7.57) | 348 (175–575) |
| Mini-Homa baseline | 98.7% (98.2%–98.9%) | 51 ms (51 ms–51 ms) | 59 ms (55 ms–60 ms) | 524 ms (442 ms–546 ms) | lost | 0.80 (0.75–0.82) | 3.25 (3.22–3.40) | 0 |
| homa_lite | 100.0% | 52 ms (52 ms–52 ms) | 138 ms (138 ms–140 ms) | 530 ms (515 ms–670 ms) | 4.7 s (4.4 s–13.1 s) | 2.61 (1.99–2.86) | 6.83 (6.63–7.65) | 2012 (1092–2128) |

### 100 ms RTT and 1% loss (seeds 1, 2, 3)

| Transport | Delivered | Small P50 | Small P99 | Medium P99 | Large P99 | Large goodput | Throughput | Switch drops |
|---|---|---|---|---|---|---|---|---|
| TCP (stream) | 100.0% (96.9%–100.0%) | 1.8 s (1.4 s–3.1 s) | 12.2 s (5.9 s–lost) | 10.6 s (6.1 s–13.1 s) | 12.4 s (6.3 s–lost) | 0.93 (0.91–1.14) | 5.47 (4.66–5.89) | 72 (65–74) |
| TCP (per message) | 100.0% | 192 ms (184 ms–287 ms) | 1.5 s (1.3 s–2.9 s) | 1.5 s (1.5 s–2.4 s) | 6.2 s (5.1 s–10.3 s) | 1.60 (1.37–2.09) | 6.70 (6.55–6.73) | 269 (148–558) |
| Mini-Homa baseline | 98.2% (96.7%–98.5%) | 51 ms (51 ms–51 ms) | 64 ms (60 ms–lost) | 668 ms (653 ms–670 ms) | lost | 0.68 (0.66–0.68) | 3.18 (3.13–3.23) | 101 (73–102) |
| homa_lite | 100.0% | 52 ms (51 ms–52 ms) | 157 ms (146 ms–516 ms) | 693 ms (584 ms–730 ms) | 4.9 s (3.4 s–15.9 s) | 2.36 (1.50–2.46) | 6.53 (6.26–6.73) | 1153 (838–3992) |


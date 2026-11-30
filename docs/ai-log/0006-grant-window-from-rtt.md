# 0006: Grant window sized from the measured RTT

- **Date:** 2026-11-24
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** architecture, debugging

## Our part

- I asked for delay experiments, which showed the baseline stuck at about 3 to 4 Mbit/s on a
  100 ms path, and then chose to fix the grant window.
- The fix was checked at 4, 20 and 100 ms, with the measured RTT recorded to tell a real effect
  from noise.
- The review I asked for found that the link rate was hard-coded.

## Student contribution

I reviewed and understood the RTT measurement and adaptive grant-window implementation,
including how the bandwidth-delay product relates to the receiver's link rate. I evaluated
the throughput, packet-drop, and latency results across the tested delays and understood why
incremental window top-ups were needed. I used Claude's explanations and results to assess
the correction and its remaining limitations.

## Prompt summary

Requested help fixing the grant-window limitation observed on longer-RTT paths. AI assisted
with RTT measurement, bandwidth-delay-product sizing, implementation, and tests. The first
approach recovered throughput but caused excessive drops and small-message latency; the
revision used incremental window top-ups. The record distinguishes measured results from
an incorrect initial diagnosis and documents remaining drops.

## What the AI produced

- An RTT measurement in the receiver (from a grant to the first byte it allows, minimum per
  sender) and a larger window for the top SRPT message: one bandwidth-delay product plus
  `rtt_bytes`. Tests in `tests/test_lite_window.py`.

## What worked

- The measured RTT matched the paths: 4.4 to 4.6, 20.3 to 20.4 and 100.4 to 100.6 ms.
- At 100 ms RTT, throughput went from 4.03 to 7.66 Mbit/s (TCP 7.68) and every message was
  delivered (813 / 823 before).

## What failed or was incomplete

1. **The first version topped up the window in a single grant.** At 100 ms that is 125 KB sent at
   100 Mbit/s into a 100-packet queue: about 9,000 drops and a small-message P99 of 564 ms.
2. **A change at 4 ms RTT was misdiagnosed** as an inflated RTT measurement. The recorded RTT was
   correct (about 4.5 ms); the difference was run-to-run noise in a bin of 42 messages.
3. **Drops remained at 100 ms** (2,672 in bands 1 to 3): a demoted message's in-flight data
   overflows a lower band.
4. **The link rate was fixed at 10 Mbit/s.** Found by the review I asked for.

## What we changed

- Grants top up the window in steps of about `rtt_bytes`, so a large window never arrives as one
  burst. This fixed most of the drops.
- The 4 ms difference is reported as noise, not as an effect.
- `run_experiment.py` passes the bottleneck rate (`--bw`) to homa_lite.
- The remaining drops at 100 ms were documented as open; the incoming budget later removed most
  of them (entry 0009).

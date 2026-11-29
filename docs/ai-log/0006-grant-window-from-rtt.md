# 0006: Grant window sized from the measured RTT

- **Date:** 2026-11-24
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** architecture, debugging

## Student contribution

I reviewed and understood the RTT measurement and adaptive grant-window implementation,
including how the bandwidth-delay product relates to the receiver's link rate. I evaluated
the throughput, packet-drop, and latency results across the tested delays and understood why
incremental window top-ups were needed. I used Claude's explanations and results to assess
the correction and its remaining limitations.

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Requested help fixing the grant-window limitation observed on longer-RTT paths. AI assisted
with RTT measurement, bandwidth-delay-product sizing, implementation, and tests. The first
approach recovered throughput but caused excessive drops and small-message latency; the
revision used incremental window top-ups. The record distinguishes measured results from
an incorrect initial diagnosis and documents remaining drops.

## What the AI produced

- An RTT measurement in the receiver: when it sends a grant it notes the first byte the grant
  allows and the time; when that byte arrives, the difference is one RTT plus queueing. It keeps
  the minimum per sender.
- A per-slot grant window: the top SRPT message gets one bandwidth-delay product plus
  `rtt_bytes` (`link_mbps` × min RTT + `rtt_bytes`); the others keep the baseline's
  2 × `rtt_bytes`. Settings `adaptive_window` and `link_mbps`.
- Tests in `tests/test_lite_window.py`.

## What worked

- The measured RTT matched the emulated paths: 4.4 to 4.6, 20.3 to 20.4 and 100.4 to 100.6 ms.
- At 100 ms RTT, throughput went from 4.03 to 7.66 Mbit/s (TCP 7.68) and every message was
  delivered (813 / 823 before).
- Small messages stayed far ahead of TCP: P99 142 ms against TCP's 6.6 s.

## What failed or was incomplete

1. **The first version topped up the window in a single grant.** At 100 ms RTT that is a 125 KB
   grant, which the sender sends at 100 Mbit/s straight into a 100-packet switch queue.
   Throughput recovered (7.4 Mbit/s), but there were about 9,000 drops (4,111 of them in band 7,
   from retransmissions) and the small-message P99 rose to 564 ms.
2. **A change at 4 ms RTT was misdiagnosed.** The AI first thought the RTT measurement was
   inflated on the short path. Recording the measured value showed it was correct (about 4.5 ms),
   and at 4 ms the window is identical to the baseline's. The difference was run-to-run noise: the
   medium-size bin had only 42 messages, so its P99 was a single message.
3. **Drops remain at 100 ms RTT** (2,672 in bands 1 to 3). When a shorter message arrives, the
   message with the large window is demoted, and the data it already has in flight waits in a
   lower band and overflows it.

## What we changed

- Grants top up the window in steps of about `rtt_bytes`, the same rhythm as the baseline, so a
  large window never reaches the switch as one burst. This fixed most of the drops.
- The 4 ms result is reported as run-to-run variation, not as an effect of the window.
- The remaining drops are documented in `docs/design.md`, with two possible fixes: shrink a
  demoted message's window gradually, or cap the total granted data across all messages (see
  entry 0009).
- Separately, a review found that `link_mbps` was fixed at 10 Mbit/s. `run_experiment.py` now
  passes the bottleneck rate (`--bw`) to `homa_lite`, so the window is sized correctly on other
  links.

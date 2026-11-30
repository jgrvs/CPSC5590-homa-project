# 0006: Grant window sized from the measured RTT

- **Who:** Alireza
- **Tool / model:** Claude
- **Stage:** architecture, debugging
- **Related commit / PR:** #6

## Our part

- **Test a longer path.** Delay is one of the conditions in our proposal, and Homa's fixed window
  assumes a datacenter round trip. On a 100 ms path the baseline reached only about
  4 Mbit/s of the 10 Mbit/s link.
- **Size the window separately instead of raising `rtt_bytes`.** Raising `rtt_bytes` to the
  bandwidth-delay product fixed throughput but caused 22,682 drops, because it also raised the
  unscheduled data every message sends without asking (entry 0007). The window and the
  unscheduled amount are two different jobs.
- **Give the large window only to the top SRPT message.** One message is enough to fill the link;
  giving every granted message a full window would multiply the data queued at the switch.
- **Check 4, 20 and 100 ms with the measured RTT recorded.** At 4 ms the new window equals the
  baseline's, so any change there must be noise. Recording the RTT showed the measurement was
  right and separated real effects from run-to-run variation.
- **Use the real link rate.** The window depends on the bottleneck rate, so it is taken from the
  experiment's `--bw` instead of a fixed 10 Mbit/s.

## Prompts

1. Run the delay experiments, so we can see how a longer round-trip time affects the
   implementation.
2. Fix the grant-window limitation those experiments showed. Keep the unscheduled amount at
   `rtt_bytes`, and size the grant window separately: have the receiver measure the RTT to each
   sender (from sending a grant to the arrival of the first byte it allows, keeping the minimum)
   and give the top SRPT message one bandwidth-delay product plus `rtt_bytes`, using the link
   rate as a setting. The other messages keep the baseline window. Add tests, and rerun at 4, 20
   and 100 ms RTT with the measured RTT recorded.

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
4. **The link rate was fixed at 10 Mbit/s.** Found in a review of the whole project.

## What we changed

- Grants top up the window in steps of about `rtt_bytes`, so a large window never arrives as one
  burst. This fixed most of the drops.
- The 4 ms difference is reported as noise, not as an effect.
- `run_experiment.py` passes the bottleneck rate (`--bw`) to homa_lite.
- The remaining drops at 100 ms were documented as open. By the incoming-budget work, after
  fast loss recovery, they were 1,378 per run counted over all bands, and the budget cut them to
  11 (entry 0009).

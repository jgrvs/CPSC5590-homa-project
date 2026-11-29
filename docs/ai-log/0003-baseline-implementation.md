# 0003: Baseline implementation, tests and first measurements

- **Date:** 2026-11-02
- **Who:** Josiah
- **Tool / model:** Claude Code (Fable 5.1)
- **Stage:** baseline code, tests, debugging
- **Related commit / PR:** the PR that adds `src/homa_baseline/` and `experiments/`

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Asked AI to implement the proposed baseline design on a feature branch and prepare it for
partner review. AI produced protocol code, tests, the experiment harness, and initial
measurements. Testing exposed timer, timeout, and ARP problems that were corrected and
recorded before freezing the working baseline. Further reliability and scheduling extensions
remained part of the work beyond that baseline.

## What the AI produced

- `src/homa_baseline/`: the five-packet wire format, sender and receiver state machines, and a
  threaded UDP transport with per-packet DSCP (about 700 lines).
- `tests/`: 50 tests, including a fake clock and fake lossy network so the protocol logic is
  tested without sockets, plus loopback tests over real UDP.
- `experiments/`: the switch priority queues, a seeded workload generator, Homa and TCP
  measurement applications, a Mininet runner and an analysis/plotting script.
- A first measurement of the baseline against TCP, repeated after each fix below.

## What worked

- The protocol worked end to end on the first Mininet run: messages of all sizes were delivered,
  grants and priorities behaved as designed, and small-message latency was two orders of
  magnitude below TCP's from the start.
- The unit-test harness paid for itself immediately: every protocol bug below was reproduced as a
  deterministic test before being fixed.
- The AI diagnosed its own problems from evidence (switch band counters, per-packet traces it
  added to the transport, tcpdump captures) rather than from guesses, and its first hypothesis was
  wrong twice (see below), which the traces corrected.

## What failed or was incomplete

1. **Wrong expectations in its own tests (5 of 49).** Two tests keyed grants by `msg_id` alone,
   which collides across senders because every sender numbers from 1 (the receiver keys by
   `(address, id)` for exactly this reason). One asserted a `RESEND` carries priority 7 when by
   design it carries the grant priority. One assumed a 20 KB message would not be fully granted
   by its first grant. One compared the sender's window to a grant the test itself had dropped.
   The implementation was right in all five cases.
2. **Resend timer scaled for a datacenter, not for 10 Mbit/s.** `resend_interval = 20 ms` is far
   longer than Homa's kernel default in RTTs but shorter than the time a priority-0 window waits
   behind three higher-priority windows on our bottleneck. The receiver re-requested data that was
   merely queued, the sender resent it at top priority, the originals arrived as duplicates, and
   the lowest bands overflowed. First run: 28% of large messages failed, 1450 drops in band 0.
   The kernel module uses the same silence rule, so this was a parameter problem, fixed by
   setting the default to 200 ms with the reasoning recorded in `config.py`.
3. **Receiver dropped messages that were waiting on the receiver.** The design said the 1 s
   receiver timeout applies only while the receiver expects data; the code applied it always. A
   large message whose sender also had a shorter message got no grants (correct, SRPT), then was
   dropped for "silence" (wrong), and the sender failed it 5 s later. The kernel module exempts
   this case explicitly ("we've received everything that we've granted"). Fixed, with a
   regression test.
4. **The emulated switch starved ARP.** The `prio` qdisc's filters classify IP only; ARP fell
   through to the lowest band, which is saturated by priority-0 data. The receiver's unicast
   neighbor probes to one sender got no replies through that band, the kernel marked the neighbor
   failed and black-holed that sender for about a second while re-resolving, and every `DONE` and
   `RESEND` sent in that window vanished with no error counter anywhere. Symptom: clusters of 6–7
   consecutive tiny messages from one sender failing in a loss-free run. The AI first suspected
   the protocol, then socket buffers, then ARP; the per-packet traces showed the receiver had sent
   every `DONE`, and tcpdump on both ends showed the ARP replies leaving the sender and never
   reaching the receiver. Fixed by sending unclassified frames to the top band and by installing
   static ARP entries in the harness.
5. **Predicted and confirmed: no `PING` means spurious failures.** With 4 senders, a 825 KB
   message got all its unscheduled packets through in 11 ms, then no grant for 10 s because its
   sender kept producing shorter messages, and the sender gave up at 5 s. Under 1% loss, lost
   single-packet messages and lost `DONE`s fail the same way (20 of 823 messages). This is the
   gap the proposal assigns to the student phase; the baseline leaves it as is.

## What we changed

Items 2–4 were fixed in the baseline because they prevented it from handling the common case the
proposal says the baseline should cover; the fixes are recorded here and in the code comments
rather than hidden. Item 5 is left for the student work, along with the other limitations listed in
`docs/design.md`: sender pacing, incast control of unscheduled bytes, a starvation guard for the
longest messages, adaptive timers, and the large-message tail (P99 8 s vs TCP's 5.5 s), which is
the baseline's clearest weakness in the measurements.

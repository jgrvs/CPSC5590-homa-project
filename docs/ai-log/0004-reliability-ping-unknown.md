# 0004: Reliability for homa_lite: PING / UNKNOWN

- **Who:** Alireza
- **Tool / model:** Claude
- **Stage:** architecture, extension code, debugging, tests
- **Related commit / PR:** #6

## Our part

- **Test under loss before changing anything.** The baseline was built without PING / UNKNOWN,
  so loss was where it was most likely to break. At 1% loss senders reported 17 failures:
  10 messages had been delivered but their DONE was lost, 6 one-packet messages never arrived,
  and 1 large message was never granted for 5 s.
- **Fix reliability first.** These were the only results where messages were lost or reported
  wrongly. Latency comparisons mean little while messages can disappear.
- **Use PING / UNKNOWN, as in real Homa.** Only the sender can notice a lost DONE or a
  message whose every packet was lost: the receiver cannot ask for a message it never saw. So
  the sender has to ask, and the receiver has to remember finished messages long enough to
  answer without delivering them twice.
- **Move the work onto Josiah's subclass structure.** The baseline has to stay frozen for the
  comparison, and `homa_lite` should hold only the changes, so each one can be read and explained
  on its own.
- **Accept a higher small-message P99 under loss.** A lost one-packet message now arrives after
  one PING interval instead of never. Delivering it late is better than losing it, and the
  baseline's lower P99 only looked better because lost messages were left out (entry 0008).

## Prompts

1. Run the loss experiment too, so we can see how the baseline handles packet loss.
2. Prepare a plan for improving reliability based on the failures we observed.
3. Implement the proposed reliability fix: add PING and UNKNOWN as in real Homa, so a sender asks
   about a message it has not heard about, and keep finished messages long enough that a late
   PING cannot cause a second delivery.

## What the AI produced

- A breakdown of the 17 failures at 1% loss: 10 lost DONE packets, 6 messages whose only packet
  was lost, and 1 large message never granted for 5 s.
- The PING / UNKNOWN code in `src/homa_lite/` and its tests (`tests/test_lite_reliability.py`,
  `tests/test_lite_transport.py`, and the baseline tests rerun against homa_lite).

## What worked

- Delivery went from 822 / 816 / 806 of 823 (baseline, 0 / 1 / 3% loss) to 823 / 823 / 823, with
  no duplicates.
- Overhead was small: 173 PINGs out of about 19,000 packets at 3% loss.
- With the receiver set to ignore PING, the failure-case tests fail, so the tests catch the bug.

## What failed or was incomplete

1. **The first plan resent data immediately when a PING arrived for an in-progress message.**
   That data can simply be waiting in a low-priority queue, so resending it at top priority is the
   retransmission storm from entry 0003. It was dropped before any code was written.
2. **The first version copied all six baseline files** (about 800 lines) instead of subclassing
   the baseline as the design requires. It was rewritten as subclasses.
3. **A test for the "message waiting for its SRPT turn" case did not reproduce that case**,
   because the fake network delivers packets instantly. It was rewritten.
4. **The check that the tests catch the bug hung**, because it disabled PING by setting
   `ping_interval` to 10^9 s and the fake clock then advanced by that much. It was replaced by
   patching the receiver.
5. **A stale UNKNOWN caused wasted resends.** Found in a review of the whole project. A PING can
   overtake the message's own queued data, so the receiver answers UNKNOWN for a message still on
   its way, and the first version restarted it from byte 0: 51 data packets for a 43-packet
   message.

## What we changed

- No RESEND on PING: an in-progress message only gets a keepalive GRANT.
- On UNKNOWN the sender resends only the unscheduled part and keeps its progress; a test covers
  the overtaking case.
- Finished messages are remembered for 6 s, longer than a sender keeps pinging, so a late PING
  cannot cause a second delivery.

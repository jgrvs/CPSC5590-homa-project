# 0004: Reliability for homa_lite: PING / UNKNOWN

- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** architecture, debugging, tests

## Our part

- Before any fix, I had the baseline run against TCP and then under loss, to see where it fails.
  The loss runs showed 17 sender failures at 1% loss, and I chose reliability as the first thing
  to improve.
- I asked for a plan before any code, then reviewed the results of each run.
- When Josiah's design required improvements to subclass the frozen baseline, we moved the work
  onto that structure.
- I later asked for a review of the whole project "like a critic instructor". That review found
  the stale-UNKNOWN problem below.

## Student contribution

I used Claude as a development assistant and reviewed its proposed code, explanations,
tests, and experimental results. I understood the PING/UNKNOWN recovery mechanism and the
difference between an undelivered message and a delivered message whose DONE notification
was lost. I evaluated the recovery results, timing costs, and stale-UNKNOWN correction, and
requested further checks of the implementation.

## Prompt summary

Requested a plan for improving baseline reliability and then asked AI to implement the
extension. The investigation concerned sender-reported failures caused by lost completion
notifications, fully lost messages, and messages waiting for grants. AI assisted with
PING/UNKNOWN handling, tests, and subsequent revisions. The record below describes failed
approaches, the stale-UNKNOWN issue, and delivery measurements against the baseline.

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
5. **A stale UNKNOWN caused wasted resends.** Found by the review I asked for. A PING can overtake
   the message's own queued data, so the receiver answers UNKNOWN for a message still on its way,
   and the first version restarted it from byte 0: 51 data packets for a 43-packet message.

## What we changed

- No RESEND on PING: an in-progress message only gets a keepalive GRANT.
- On UNKNOWN the sender resends only the unscheduled part and keeps its progress; a test covers
  the overtaking case.
- Finished messages are remembered for 6 s, longer than a sender keeps pinging, so a late PING
  cannot cause a second delivery.
- The higher small-message P99 under loss (311 ms at 3%) is explained in `docs/design.md`: a lost
  one-packet message now arrives after one PING interval instead of being left out of the
  statistics. This later led to counting lost messages in P99 (entry 0008).

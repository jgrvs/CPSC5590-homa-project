# 0004: Reliability for homa_lite: PING / UNKNOWN

- **Date:** 2026-11-24
- **Student leading the interaction:** Alireza
- **Tool / model:** Claude
- **Stage:** architecture, debugging, tests

## Student contribution

I used Claude as a development assistant and reviewed its proposed code, explanations,
tests, and experimental results. I understood the PING/UNKNOWN recovery mechanism and the
difference between an undelivered message and a delivered message whose DONE notification
was lost. I evaluated the recovery results, timing costs, and stale-UNKNOWN correction, and
requested further checks of the implementation.

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Requested a plan for improving baseline reliability and then asked AI to implement the
extension. The investigation concerned sender-reported failures caused by lost completion
notifications, fully lost messages, and messages waiting for grants. AI assisted with
PING/UNKNOWN handling, tests, and subsequent revisions. The record below describes failed
approaches, the stale-UNKNOWN issue, and delivery measurements against the baseline.

## What the AI produced

- An analysis of the baseline's 17 sender failures in the 1% loss run, split into three causes:
  a lost `DONE` (10), a message whose every packet was lost (6), and a large message not granted
  for 5 s (1).
- `PING` / `UNKNOWN` in `src/homa_lite/`: after 300 ms without hearing from the receiver, the
  sender sends `PING`. The receiver replies `DONE` (already finished), `UNKNOWN` (never heard of
  it; the sender resends) or a keepalive `GRANT` (still in progress). Tombstones last 6 s instead
  of 1 s.
- Tests: the baseline's protocol tests rerun against `homa_lite`, plus new tests in
  `tests/test_lite_reliability.py` and `tests/test_lite_transport.py`.

## What worked

- Delivery went from 822 / 816 / 806 of 823 (baseline, 0 / 1 / 3% loss) to 823 / 823 / 823, with
  no duplicates in any run.
- Overhead was small: 173 `PING`s out of about 19,000 packets at 3% loss.
- The tests catch the bug: with the receiver set to ignore `PING`, the failure-case tests fail.

## What failed or was incomplete

1. **The first plan resent data immediately when a `PING` arrived for an in-progress message.**
   That data can simply be waiting in a low-priority switch queue, so resending it at top
   priority is the retransmission storm described in entry 0003 (item 2). It was dropped before
   any code was written; the receiver's own 200 ms `RESEND` timer handles missing data.
2. **The first version copied all six baseline files into `homa_lite/` and edited them** (about
   800 lines). The design requires subclassing the baseline (`sender_cls`, `receiver_cls`,
   `config_cls`). It was rewritten as subclasses, so `homa_lite/` holds only the changes.
3. **A test meant to check the "message waiting for its SRPT turn" case did not reproduce that
   situation**, because the fake test network delivers packets instantly. It was rewritten.
4. **The check that the tests catch the bug hung.** It turned `PING` off by setting
   `ping_interval` to 10^9 s, and the fake-clock tests then advanced time by 10^9 s. It was
   replaced by patching the receiver to ignore `PING`.
5. **A stale `UNKNOWN` caused wasted resends.** Found later in a review of the whole project. A
   `PING` travels at priority 7 and can overtake the message's own data still queued at a lower
   priority, so the receiver answers `UNKNOWN` for a message that is on its way. The first
   version then restarted the message from byte 0: 51 data packets for a 43-packet message in a
   unit test.

## What we changed

- No `RESEND` on `PING`: a `PING` for an in-progress message only gets a keepalive `GRANT`, so
  repeated pings cannot trigger retransmission of data that is only queued.
- On `UNKNOWN` the sender now resends only the unscheduled part (the first `rtt_bytes`) and keeps
  its progress; if the receiver really lost the rest, its `RESEND` timer asks for it. A test
  covers the overtaking case.
- Tombstones last 6 s, longer than a sender keeps pinging, so a late `PING` cannot cause a second
  delivery.
- Small-message P99 under loss looks worse than the baseline's (311 ms at 3% loss). That is
  because a fully lost single-packet message now arrives after one `ping_interval` instead of
  being dropped from the statistics. This was explained in `docs/design.md`, and later led to
  counting lost messages in P99 (entry 0008).

# 0005: Starvation guard for large messages

- **Who:** Alireza
- **Tool / model:** Claude
- **Stage:** extension code, tests, debugging
- **Related commit / PR:** #6

## Our part

- **Fix starvation next.** After the reliability fix, large messages finished instead of failing,
  but late: the slowest 825 KB message took about 11 s, worse than TCP.
- **Keep SRPT and add a small guard, as the kernel module does.** SRPT is what keeps small
  messages fast, so replacing it would undo Homa's main benefit. Giving a small share of grants
  to the oldest waiting message bounds the worst case and leaves SRPT in charge of everything
  else.
- **Compare several shares over three seeds before picking one.** One seed had an extreme case,
  and a choice based on it alone could mislead. We kept 10%: it removes most of that case for a
  small cost to the median large message (484 to 509 ms).

## Prompts

1. Fix the starvation of large messages under SRPT. Following the kernel module, give a small
   share of granted bytes (start with 10%, configurable, 0 turns it off) to the oldest message
   SRPT is not currently serving. Keep the same in-flight limit as SRPT's own grants, and add
   tests that fail when the guard is off.
2. Compare shares of 0, 5, 10, 20 and 30% with three seeds, and show the effect on large- and
   small-message latency before we pick the default.

## What the AI produced

- A guard in `src/homa_lite/receiver.py` that gives 10% of granted bytes to the oldest message
  SRPT is not serving (`fifo_grant_fraction`), and tests in `tests/test_lite_starvation.py`.
- A sweep of the share (0, 5, 10, 20, 30%) and repeat runs with three seeds.

## What worked

- In seed 1 the guard cut the large-message P99 from 9.8 s to 8.4 s (10%) or 7.2 s (20%).
- Small messages were not affected.
- With the guard disabled, the guard tests fail.

## What failed or was incomplete

1. **The first version pushed one message past the in-flight limit** (2 × `rtt_bytes`). A
   baseline test rerun against homa_lite caught it.
2. **The first two starvation tests measured at the wrong moment.**
3. **The results table labelled the maximum as "P99"** (10.9 s instead of the real 9.8 s), from a
   quick script with a different percentile method. Found in a review of the whole project.
4. **A guard grant's priority was not remembered**, so a later RESEND used the wrong priority.
   Also found by that review.
5. **The guard does not close the gap to TCP.** The largest messages still finish later than
   TCP's (seeds 2 and 3: 2.5 to 2.7 s against 1.8 to 2.1 s P99). This is SRPT's trade-off and had
   to be stated plainly.

## What we changed

- The guard applies only to messages SRPT is not serving and keeps the same in-flight limit.
- The tests define starvation as "SRPT is not serving the message".
- The table was rebuilt from `analyze.py`'s own numbers, with the maximum as its own column.
- The guard now stores the priority it granted at.

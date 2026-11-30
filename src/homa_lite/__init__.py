"""Improved Mini-Homa: extends homa_baseline by subclassing it; the baseline files stay frozen.

Extensions were developed with continued AI assistance and evaluated under student direction.
See docs/ai-log/ for assistance, decisions, and validation evidence.

Changes from the baseline:
- Reliability: PING/UNKNOWN. A sender that hears nothing about a message asks the receiver,
  which answers DONE (finished), UNKNOWN (never seen: send it again) or a keepalive GRANT
  (still in progress). See docs/design.md, "homa_lite: reliability".
- Starvation guard: a share of grants (fifo_grant_fraction, 10%) goes to the oldest message
  SRPT is not serving, so the largest messages cannot wait forever behind shorter ones. See
  docs/design.md, "homa_lite: starvation guard".
- Grant window from the measured RTT: the receiver measures the RTT to each sender and gives the
  top SRPT message one bandwidth-delay product of grants, so long paths can fill the link. See
  docs/design.md, "homa_lite: grant window from the measured RTT".
- Fast loss recovery: the receiver also requests a gap once it is resend_interval old (4 RTTs on
  a long path) while other data keeps arriving (gap_timer), and sooner once 3 packets have
  arrived past it and it has lasted 2 RTTs (fast_resend). See docs/fast-resend/tables.md.
- Incoming budget: the receiver keeps at most max_incoming (40 KB) granted but not yet received
  over all messages, granted in SRPT order and never below the top message's window plus
  rtt_bytes. See docs/design.md, "homa_lite: incoming budget".
"""

from .config import HomaConfig
from .sender import OutMessage, OutState
from .transport import Transport

__all__ = ["HomaConfig", "OutMessage", "OutState", "Transport"]

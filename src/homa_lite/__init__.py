"""Improved Mini-Homa: extends homa_baseline by subclassing it; the baseline files stay frozen.

Extensions were developed with continued AI assistance and evaluated under student direction.
See docs/ai-use.md and docs/ai-log/ for assistance, decisions, and validation evidence.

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
"""

from .config import HomaConfig
from .sender import OutMessage, OutState
from .transport import Transport

__all__ = ["HomaConfig", "OutMessage", "OutState", "Transport"]

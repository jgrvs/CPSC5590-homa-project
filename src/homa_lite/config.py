"""homa_lite parameters: the baseline's HomaConfig plus the ones homa_lite's changes need."""

from dataclasses import dataclass

from homa_baseline import config as base


@dataclass(frozen=True)
class HomaConfig(base.HomaConfig):
    # Sender: time without any packet from the receiver before the sender sends a PING for the
    # message, and the spacing between repeated PINGs. Longer than resend_interval, so while the
    # receiver is still expecting data its own RESEND timer acts first and PINGs are only for
    # the cases it cannot see: a lost DONE, or a message whose every packet was lost.
    ping_interval: float = 0.300

    # Receiver: how long a finished message is remembered, so that a late duplicate or a PING
    # gets DONE instead of UNKNOWN. If it is forgotten while its sender is still pinging (its
    # DONE was lost), the PING gets UNKNOWN, the sender sends the message again, and the
    # application receives it twice. A sender pings for at most sender_timeout, so remembering
    # a message a little longer than that rules this out. (The baseline used receiver_timeout,
    # 1 s.)
    tombstone_lifetime: float = 6.0

    # Receiver: share of granted bytes reserved for the oldest message that still needs grants,
    # whatever its size or sender. Pure SRPT lets a large message wait behind an endless supply
    # of shorter ones; this bounds the wait. After the SRPT scheduler has granted
    # fifo_grant_increment * (1 - f) / f bytes, the oldest message gets one grant of
    # fifo_grant_increment bytes, so it receives a fraction f of all grants. 0 turns it off
    # (pure SRPT, as in the baseline).
    fifo_grant_fraction: float = 0.10
    fifo_grant_increment: int = 10_000

    # Receiver: rate of its own downlink, in Mbit/s (a Homa receiver is assumed to know its link
    # speed). Used with the measured RTT to size the grant window of the top SRPT message to one
    # bandwidth-delay product. The default matches the experiment's 10 Mbit/s bottleneck.
    link_mbps: float = 10.0

    # Receiver: size the top message's grant window from the measured RTT (False: the
    # baseline's fixed window of rtt_bytes to 2 * rtt_bytes for every message).
    adaptive_window: bool = True

    # Receiver: limit on incoming bytes, everything granted (or sent unscheduled) but not yet
    # received, summed over all messages. Each message's window is limited, but with overcommit
    # and with messages that SRPT has demoted the total is not, and during incast it can exceed
    # what one switch priority queue holds (100 packets, 140 KB), which then drops packets.
    # Grants are made in SRPT order until the budget is used, so the shortest messages still go
    # first; the starvation guard's grants obey it too. The limit is never below the top
    # message's window plus rtt_bytes, so on a long path the top message can still fill the
    # link. 0 turns the limit off.
    # 40 KB was the best of 40, 60, 80 and 120 KB under 8-sender incast (priority-0 drops,
    # median over 3 seeds x 2 runs: 165 -> 52), and at 100 ms RTT it cut switch drops from about
    # 1,400 to 11 per run at the same throughput (experiments/run_budget_sweep.sh,
    # run_budget_conditions.sh). Larger values change little: the total rarely exceeds them.
    max_incoming: int = 40_000

    # Receiver, fast resend tier 1: request a gap once it is resend_interval old, even while
    # data keeps arriving (the baseline only asks after the whole message goes quiet).
    gap_timer: bool = True

    # Receiver, fast resend tier 2: request a gap early once fast_resend_packets packets' worth
    # of data has arrived past it and it has lasted max(fast_resend_min_hold, 2 * measured RTT).
    # The hold lets packets reordered by the priority queues arrive before we call them lost.
    fast_resend: bool = True
    fast_resend_packets: int = 3
    fast_resend_min_hold: float = 0.010

    # Tier 1's wait, and the minimum spacing between RESENDs for the same gap.
    gap_timer_rtt_mult: float = 4.0

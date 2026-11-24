"""Tunable parameters for the Mini-Homa baseline.

Defaults follow the reference implementation's policy (PlatformLab/Homa, Policy.cc) scaled to
our emulated network: 1400-byte payloads, 8 priority levels, four unscheduled tiers above four
scheduled tiers, and an overcommitment degree of 4.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class HomaConfig:
    # Message data carried by one DATA packet. 18 bytes of Homa header + 8 UDP + 20 IP = 1446,
    # comfortably under a 1500-byte MTU.
    max_payload: int = 1400

    # Bytes a sender may transmit before receiving any grant. Homa sets this to one
    # bandwidth-delay product so the first grant can arrive just as the unscheduled data runs out.
    # On the default topology (10 Mbit/s, ~4 ms RTT) the BDP is about 5 KB; 10 KB is deliberately
    # generous. A receiver keeps between rtt_bytes and 2 * rtt_bytes granted-but-unreceived.
    rtt_bytes: int = 10_000

    # Number of senders granted to concurrently (one message per sender).
    overcommit: int = 4

    # Priority levels available in the network (DSCP class selectors CS0..CS7).
    num_priorities: int = 8

    # Unscheduled priority tiers by total message length: <= cutoff[0] gets the top level,
    # <= cutoff[1] the next, and so on; anything larger gets the lowest unscheduled level.
    unsched_cutoffs: tuple[int, ...] = (1400, 5600, 15_000)

    # Receiver: time without new data for a message before it asks for what is missing. This
    # must exceed the longest time granted data can legitimately sit in the switch, or the
    # receiver re-requests packets that are merely queued at low priority, the sender resends
    # them at top priority, and the duplicates overflow the queues. With overcommit 4 and a
    # 2 * rtt_bytes window per message, the lowest-priority window can wait behind roughly
    # overcommit * 2 * rtt_bytes = 80 KB plus unscheduled bursts, about 100 ms at 10 Mbit/s.
    # (The first version used 20 ms and lost 28% of large messages to exactly this storm.)
    resend_interval: float = 0.200

    # Receiver: time without any packet from the sender before an incomplete message is dropped.
    receiver_timeout: float = 1.0

    # Sender: time without any packet from the receiver before an unfinished message fails.
    sender_timeout: float = 5.0

    # Priority for GRANT/RESEND/DONE/BUSY and for retransmitted data.
    control_priority: int = 7
    resend_priority: int = 7

    @property
    def max_priority(self) -> int:
        return self.num_priorities - 1

    @property
    def max_scheduled_priority(self) -> int:
        """Highest level used for granted data; everything above is reserved for unscheduled."""
        return max(0, self.max_priority - (len(self.unsched_cutoffs) + 1))

    def unscheduled_priority(self, total_len: int) -> int:
        """Priority for the unscheduled part of a message of this length."""
        rank = sum(1 for cutoff in self.unsched_cutoffs if total_len > cutoff)
        return max(0, self.max_priority - rank)

    def unscheduled_limit(self, total_len: int) -> int:
        return min(total_len, self.rtt_bytes)

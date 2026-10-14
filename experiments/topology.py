"""Shared Mininet topology: N senders and one receiver around a single switch.

    s1 ... sN  --(edge links)--  sw  --(bottleneck)--  rx

The switch->receiver link is the bottleneck, which is where Homa's receiver-driven
scheduling matters: many senders converge on one downlink (incast).
"""

from mininet.link import TCLink
from mininet.net import Mininet
from mininet.nodelib import LinuxBridge
from mininet.topo import Topo


class IncastTopo(Topo):
    def build(self, senders=4, edge_bw=100, bottleneck_bw=10, delay="1ms", loss=0, queue=100):
        sw = self.addSwitch("sw1")
        rx = self.addHost("rx")
        self.addLink(rx, sw, bw=bottleneck_bw, delay=delay, loss=loss, max_queue_size=queue)
        for i in range(1, senders + 1):
            host = self.addHost(f"s{i}")
            self.addLink(host, sw, bw=edge_bw, delay=delay)


def build_net(**topo_args):
    """Build (but don't start) the network.

    LinuxBridge instead of Open vSwitch so it runs in a plain privileged container
    with no OVS kernel module and no controller.
    """
    return Mininet(
        topo=IncastTopo(**topo_args),
        switch=LinuxBridge,
        link=TCLink,
        controller=None,
        autoSetMacs=True,
    )

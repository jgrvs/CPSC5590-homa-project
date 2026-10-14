#!/usr/bin/env python3
"""Environment smoke test: bring up the incast topology, ping, and push TCP and UDP through it.

Run as root inside the dev container:
    python3 experiments/smoke_test.py          # run checks and exit
    python3 experiments/smoke_test.py --cli    # drop into the Mininet CLI afterwards
"""

import argparse
import sys
import time

from mininet.cli import CLI
from mininet.log import info, setLogLevel
from topology import build_net


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--senders", type=int, default=4)
    parser.add_argument("--cli", action="store_true", help="open the Mininet CLI after the checks")
    args = parser.parse_args()

    setLogLevel("info")
    net = build_net(senders=args.senders)
    net.start()
    ok = True
    try:
        info("*** Ping all\n")
        loss = net.pingAll()
        ok &= loss == 0

        rx, s1 = net.get("rx", "s1")

        info("*** TCP s1 -> rx (iperf3, 3s; expect roughly the 10 Mbit/s bottleneck)\n")
        rx.cmd("iperf3 -s -D")
        time.sleep(0.5)
        out = s1.cmd(f"iperf3 -c {rx.IP()} -t 3")
        info(out)
        ok &= "receiver" in out
        rx.cmd("pkill iperf3")

        info("*** UDP s1 -> rx (one datagram)\n")
        rx.cmd(
            'python3 -c "import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); '
            "s.bind(('0.0.0.0', 9000)); s.settimeout(5); print(s.recvfrom(1500)[0].decode())\" "
            "> /tmp/udp_rx.txt 2>&1 &"
        )
        time.sleep(0.5)
        s1.cmd(
            'python3 -c "import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); '
            f"s.sendto(b'hello-udp', ('{rx.IP()}', 9000))\""
        )
        time.sleep(0.5)
        got = rx.cmd("cat /tmp/udp_rx.txt").strip()
        info(f"rx received: {got}\n")
        ok &= got == "hello-udp"

        if args.cli:
            CLI(net)
    finally:
        net.stop()

    print("SMOKE TEST PASSED" if ok else "SMOKE TEST FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""Sanity checks that the dev environment is wired up. Replace/extend with real protocol tests."""

import socket


def test_packages_import():
    import homa_baseline  # noqa: F401
    import homa_lite  # noqa: F401


def test_udp_loopback():
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx,
    ):
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(2)
        tx.sendto(b"ping", rx.getsockname())
        data, _ = rx.recvfrom(1500)
    assert data == b"ping"

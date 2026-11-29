# 0001: Repository scaffolding and dev environment

- **Date:** 2026-10-13
- **Who:** Josiah
- **Tool / model:** Claude Code (Opus 5.5)
- **Stage:** architecture
- **Related commit / PR:** initial commit

## Reconstructed prompt summary

Reconstructed from the existing project records at the team's request. This is not a
verbatim transcript, and the wording has not been verified against the original chat.

Requested an initial development environment for the approved project idea, using the course
requirements and the team's plan as context. The interaction covered repository structure,
Docker and Mininet setup, CI, and basic environment checks. AI produced the scaffold and
corrected setup failures exposed by running those checks.

## What the AI produced

The repo layout, a Docker-based Mininet environment, an incast topology
(`experiments/topology.py`), an environment smoke test, CI, and the contributor docs. No protocol
code.

## What worked

After two fixes, lint, unit tests, and the Mininet smoke test all passed inside the container on
Docker Desktop (WSL 2 kernel): all hosts reachable, TCP limited to about 9.3 Mbit/s by the
10 Mbit/s bottleneck, UDP delivered.

## What failed or was incomplete

- The first topology imported `LinuxBridge` from `mininet.node`; it lives in `mininet.nodelib`.
  Caught by running the smoke test, which failed with an `ImportError`.
- One docstring exceeded the line length the AI had itself configured for the linter.

## What we changed

The AI corrected both after running its own checks. A design choice worth understanding: it used
a Linux bridge instead of Mininet's default Open vSwitch so that no OVS kernel module or
controller is needed inside the container. One consequence for later is that Homa's in-network
priority queues are not available by default and would have to be emulated with `tc` on the
bottleneck link.

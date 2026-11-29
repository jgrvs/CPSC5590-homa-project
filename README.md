# CPSC 5590 Project: Mini-Homa

A simplified implementation of the [Homa](https://github.com/PlatformLab/Homa) transport protocol,
built in user space over UDP and evaluated against TCP in Mininet.

**Team:** Josiah Graves, Alireza Ghaffarnia

## Idea

Homa is a receiver-driven, message-oriented datacenter transport. The receiver decides who may
send (grants), short messages are favored (shortest remaining first), and packets carry network
priorities that the switch honors. We recreate that behavior in a small UDP-based protocol and
measure whether short messages finish faster than they do over TCP under a mixed workload (many
small messages, a few large transfers, several senders converging on one receiver).

The course process is: **AI baseline → testing → identify AI limitations → student improvements →
final system.** The repo layout mirrors that. The protocol specification the baseline was built
from is [docs/design.md](docs/design.md).

## AI assistance and student work

AI assisted throughout development: design and specification, the initial protocol, later
extensions, tests, debugging, experiment tooling and analysis, and figures.
The final code includes AI-assisted extensions beyond the baseline. Student work includes
directing investigations, requesting checks, comparing alternatives, and selecting the final
configuration using measured evidence. Both partners must understand all submitted code.

AI assisted with project documentation, report structure, and drafting and refining text. We
reviewed the material for technical accuracy, checked claims against the implementation and
experimental results, and revised it where needed.

The baseline includes documented initial corrections and was then frozen as `baseline-v1`.
See [AI assistance and student contributions](docs/ai-use.md) for the scope of assistance and
recorded decisions, and [the interaction record](docs/ai-log/README.md) for supporting examples.

## Layout

| Path | Purpose |
| --- | --- |
| `src/homa_baseline/` | AI-generated working baseline, including documented initial corrections; frozen as `baseline-v1` for comparison. |
| `src/homa_lite/` | Extensions beyond the baseline, developed with continued AI assistance and evaluated under student direction. |
| `experiments/` | AI-assisted Mininet topology, priority queues, workload, measurement apps, runner, and analysis scripts. |
| `tests/` | AI-assisted pytest tests for protocol behavior and tooling. No Mininet or root needed; they also run on Windows. |
| `docs/design.md` | AI-assisted specification and subsequent design, diagnostic, and evaluation notes. |
| `docs/ai-use.md` | Scope of AI assistance, recorded student decisions, and contribution terminology. |
| `docs/ai-log/` | AI interaction record (a required deliverable). |
| `docs/figures/` | Figures produced with AI-assisted plotting tools from experiment outputs. |
| `docs/final-comparison/` | Experiment-derived tables (median and range over seeds) and one row per run, generated with AI-assisted analysis tools. |
| `results/` | Experiment output. Git-ignored; regenerate with `experiments/run_experiment.py`. |

## Setup

Mininet needs Linux network namespaces, so everything runs in a Docker container. This works the
same on Windows (Docker Desktop / WSL 2), macOS, and Linux. The only prerequisites are Git and
Docker.

```bash
git clone https://github.com/jgrvs/CPSC5590-homa-project.git
cd CPSC5590-homa-project
docker compose build
```

Verify the environment:

```bash
docker compose run --rm dev pytest -q
docker compose run --rm dev python3 experiments/smoke_test.py
```

The smoke test builds the topology below, pings every pair of hosts, runs a TCP flow through the
bottleneck, and sends a UDP datagram. It should end with `SMOKE TEST PASSED`. The `sch_htb: quantum
... is big` warnings during link setup are harmless.

## Using the transport

```python
from homa_baseline import Transport

rx = Transport(("0.0.0.0", 9000))
tx = Transport(("0.0.0.0", 0))
msg = tx.send(("10.0.0.1", 9000), b"hello")  # returns immediately
src, data = rx.recv(timeout=1.0)  # whole messages only
msg.wait(timeout=1.0)  # True once the receiver confirmed it
```

The improved version has the same API: `from homa_lite import Transport` (see
[Improved version](#improved-version-homa_lite) below).

One UDP socket and one event-loop thread per host; each message is a `DATA` burst, grants from the
receiver for anything beyond one bandwidth-delay product, `RESEND` for missing bytes, and `DONE`.
Packets carry a DSCP priority: 7 for single-packet messages and control traffic, down to 0 for the
scheduled part of the longest message. Details and the full rule set are in
[docs/design.md](docs/design.md).

## Running experiments

```bash
docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_baseline --out results/homa
docker compose run --rm dev python3 experiments/run_experiment.py --transport tcp --out results/tcp
docker compose run --rm dev python3 experiments/analyze.py results/homa results/tcp --plot results/compare.png
```

`run_experiment.py` builds the topology, installs eight priority queues on the bottleneck port (for
Homa), and runs the same seeded workload over the chosen transport: per sender, Poisson arrivals at
10 messages/s with 80% small (100 B–2 KB), 15% medium (2–50 KB) and 5% large (100 KB–1 MB)
messages, about 70% of the bottleneck's capacity with 4 senders. Useful options:

| Option | Effect |
| --- | --- |
| `--transport homa_baseline\|homa_lite\|tcp` | which implementation to measure |
| `--senders N --duration S --rate R --seed K` | workload shape; the same seed gives every transport the identical message sequence |
| `--loss P` | percent packet loss on the bottleneck link (netem) |
| `--incast-every S --incast-size B` | every S seconds all senders send one B-byte message at once |
| `--no-priority` | plain FIFO on the bottleneck instead of priority queues |
| `--homa-config rtt_bytes=5000,resend_interval=0.1` | override any `HomaConfig` field |
| `--tcp-mode stream\|per-message` | one connection per sender, or one per message |
| `--trace` / `--pcap` | per-packet protocol traces / tcpdump on `rx-eth0` and `s1-eth0`, for debugging |

Latency is measured one-way: all Mininet hosts share one kernel clock, so the sender stamps each
message and the receiver computes the latency on arrival, identically for every transport.

Each results directory holds `meta.json` (parameters, commit; `-dirty` if the working tree had
uncommitted changes), `receiver.jsonl` (one delivered
message per line), `sender_N.jsonl` (every attempted message and its outcome), `*_stats.json`
(transport and UDP counters), `qdisc_stats.json` (per-band switch counters, drops) and the hosts'
logs. `analyze.py` prints per-size-bin delivery and P50/P99/max latency over delivered messages,
plus "P99 all", which counts messages that never arrived as timeouts, and writes `summary.json`.

## Baseline results

Default workload, 4 senders, 20 s, bottleneck 10 Mbit/s with 1 ms per link. One-way latency in ms.

| Run | Delivered | ≤1.4 KB P50 / P99 | 1.4–15 KB P99 | >100 KB P99 | Throughput |
| --- | --- | --- | --- | --- | --- |
| Mini-Homa baseline | 822 / 823 | 2.8 / 11.1 | 29 | 8186 | 7.40 Mbit/s |
| TCP, one stream per sender | 823 / 823 | 283 / 5067 | 4619 | 5546 | 7.72 Mbit/s |
| Mini-Homa, 1% loss | 815 / 823 | 2.7 / 8.1 | 214 | 7570 | 6.95 Mbit/s |
| TCP, 1% loss | 823 / 823 | 114 / 5188 | 4646 | 5647 | 7.72 Mbit/s |
| Mini-Homa, no switch priorities | 821 / 823 | 18.3 / 63.1 | 98 | 3944 | 7.07 Mbit/s |

![Baseline vs TCP](docs/figures/baseline-vs-tcp.png)

What the numbers say:

- Small messages: the baseline's P99 is 11 ms against TCP's 5 s. TCP's stream puts every small
  message behind whatever large transfer is ahead of it in the same connection, and its queue at
  the bottleneck grows to the full buffer. Homa's small messages go out unscheduled at the top
  priority and bypass all of that.
- Switch priorities matter: without them the baseline's small-message P99 is 6× worse (63 ms),
  though still far ahead of TCP, because grants alone keep the queue short.
- Large messages: the baseline is worse than TCP at the tail (8 s vs 5.5 s). Strict SRPT starves
  the largest message, the lowest-priority band overflows (hundreds of drops per run), and loss
  recovery waits for a 200 ms timer. These are the baseline's known limitations.
- Under 1% loss the baseline fails about 2% of messages outright (20 of 823): a lost single-packet
  message or a lost `DONE` cannot be recovered without `PING`, and a sender gives up on a message
  that the receiver has not granted for 5 s. TCP retransmits everything but its latency stays in
  the seconds.

These numbers come from one run per row. The loss netem applies is random and not seeded, and
timing differs between machines, so reruns give somewhat different percentiles (see
[docs/design.md](docs/design.md) for repeated runs).

## Improved version: homa_lite

`src/homa_lite/` extends the frozen baseline by subclassing it (`Transport.sender_cls`,
`receiver_cls`, `config_cls`), so the directory holds only the changes. Five changes, documented
with their measurements in [docs/design.md](docs/design.md), except fast loss recovery, which is
in [docs/fast-resend/tables.md](docs/fast-resend/tables.md):

| Change | Problem in the baseline | What homa_lite does |
| --- | --- | --- |
| Reliability: `PING` / `UNKNOWN` | A lost `DONE`, a fully lost message, or a message waiting its SRPT turn all ended as a sender failure after 5 s | After 300 ms of silence the sender sends `PING`; the receiver answers `DONE`, `UNKNOWN` (sender resends the unscheduled part) or a keepalive `GRANT` |
| Starvation guard | Pure SRPT can keep the largest message waiting behind an endless supply of shorter ones | 10% of granted bytes go to the oldest message SRPT is not serving (`fifo_grant_fraction`) |
| Grant window from the measured RTT | A fixed 20 KB window per message cannot fill the link on a long path (3–4 Mbit/s of 10 at 100 ms RTT) | The receiver measures the RTT per sender and gives the top SRPT message one bandwidth-delay product (`adaptive_window`, `link_mbps`) |
| Fast loss recovery | The receiver asks for missing data only after the whole message has been silent for 200 ms | The receiver also requests a gap that is 200 ms old (4 RTTs on a long path) even while other data keeps arriving (`gap_timer`), and sooner once 3 packets have arrived past it and it has lasted 2 RTTs (`fast_resend`) |
| Incoming budget | Each message's granted data is limited, but not the total; under incast the lowest priority queue overflows (76 to 1,273 drops per run) | The receiver keeps at most 40 KB granted but not yet received over all messages (`max_incoming`), in SRPT order, never less than the top message's window plus `rtt_bytes` |

Optionally, `run_experiment.py --auto-cutoffs` computes the unscheduled priority cutoffs from the
workload instead of using the fixed ones (results in
[docs/computed-cutoffs/tables.md](docs/computed-cutoffs/tables.md)).

Run it like the baseline (`run_experiment.py` passes `--bw` to homa_lite as `link_mbps`):

```bash
docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_lite --out results/lite
docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_lite --loss 1 --out results/lite_loss1
docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_lite --delay 25ms --out results/lite_100ms
docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_lite --senders 8 --rate 5 --incast-every 2 --out results/lite_incast
docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_lite --homa-config fifo_grant_fraction=0,adaptive_window=0 --out results/lite_reliability_only
docker compose run --rm dev python3 experiments/analyze.py results/homa results/lite results/tcp --plot results/compare_lite.png
docker compose run --rm dev python3 experiments/incast_report.py results/lite_incast
docker compose run --rm dev python3 experiments/plot_incoming.py results/lite_incast results/lite_incast/incoming
```

`incast_report.py` summarizes incast runs: time for each synchronized burst to arrive in full,
small-message latency around it, and switch drops. `plot_incoming.py` plots the receiver's
incoming bytes (granted but not yet received) over the run. The incoming-budget experiments are
`experiments/run_budget_sweep.sh` (incast, four limits and two alternatives) and
`experiments/run_budget_conditions.sh` (no loss, 1% loss, 100 ms RTT), summarized with
`experiments/budget_report.py`.

## Final comparison

All four transports (TCP stream, TCP per message, the baseline, `homa_lite`) in six conditions
(no loss, 1% and 3% loss, 8-sender incast, 100 ms RTT, 100 ms RTT with 1% loss), three seeds each:
72 runs. The `homa_lite` runs are from `abab5b8`, with fast loss recovery and the 40 KB incoming
budget; the TCP and baseline runs are from `4b559dc`, and nothing they use has changed since. To reproduce (about 45 minutes;
finished runs are skipped, and a second batch on the same directory is refused):

```bash
bash experiments/run_final.sh results/final
docker compose run --rm dev python3 experiments/final_report.py results/final --figures results/final/figures
```

P99 here counts every message sent: a message that never arrived counts as a timeout ("lost").
Method, full tables and discussion are in [docs/design.md](docs/design.md#final-comparison);
the generated tables with min–max ranges are in
[docs/final-comparison/tables.md](docs/final-comparison/tables.md).

![Small-message P99, final comparison](docs/figures/final-small-p99.png)

Headline results (medians over 3 seeds):

- Delivery: `homa_lite` delivered every message in all 18 of its runs. The baseline lost
  1.0–2.4% under loss and at 100 ms RTT.
- Small messages (≤ 1.4 KB) P99 without loss: 8.1 ms for `homa_lite` and 9.0 ms for the
  baseline, against 1.2–1.4 s for TCP. Under 3% loss: 310 ms (the 300 ms `PING` timer, which
  recovers a fully lost single-packet message), against 1.3–1.9 s for TCP; the baseline's P99
  falls on a lost message.
- 100 ms RTT: `homa_lite` reaches 6.8 Mbit/s (TCP 6.8–6.9, baseline 3.25) with the lowest
  large-message P99 of the four (3.5 s). The incoming budget cut its switch drops there from a
  median of 1,356 to 55 per run.
- Incast: bursts finish in about half a second for both Homa versions, against 1.3–1.4 s for TCP.
  The incoming budget cut `homa_lite`'s drops from a median of 174 to 59 per run and its
  small-message P99 from 24 to 12 ms.
- Still open: on the short path large messages finish later than with TCP (2.7 s against
  1.9–2.1 s P99 without loss; SRPT's trade-off), and the unscheduled bytes of a burst cannot be
  held back, so some incast drops remain.

## Working in the container

The repo is mounted at `/work`, so edit files on the host with any editor and run them inside:

```bash
docker compose run --rm dev                                        # interactive shell
docker compose run --rm dev python3 experiments/smoke_test.py --cli  # Mininet CLI
docker compose run --rm dev ruff check .
docker compose run --rm dev ruff format .
```

If a Mininet run crashes and leaves interfaces behind, exiting the container cleans them up (each
`docker compose run` gets a fresh network namespace).

## Topology

`experiments/topology.py` defines the shared test network:

```
s1 ─┐
s2 ─┤
s3 ─┼── sw1 ──(bottleneck: 10 Mbit/s, 8 priority queues)── rx
s4 ─┘
```

Sender links are 100 Mbit/s; the switch-to-receiver link is the bottleneck, so the queue builds at
the receiver's downlink, which is the case Homa is designed for. Sender count, bandwidths, delay,
loss, and queue size are all parameters of `build_net()`. On the bottleneck port the runner replaces
Mininet's single FIFO with `htb → prio (8 bands) → netem`, classifying by DSCP
(`experiments/priority_qdisc.py`).

The switch is a Linux bridge rather than Open vSwitch so that it runs in a plain privileged
container with no OVS kernel module and no controller.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the branch workflow, how the baseline and improved
code are kept apart, and how to log AI interactions.

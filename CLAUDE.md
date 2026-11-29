# Project context for AI assistants

CPSC 5590 class project: a simplified Homa transport over UDP, compared against TCP in Mininet.
Read `README.md` and `CONTRIBUTING.md` first.

## Rules

- **Frozen baseline:** once the `baseline-v1` tag exists, do not modify `src/homa_baseline/`.
  Improvements go in `src/homa_lite/`.
- The students must understand everything submitted. Prefer small, readable, standard-library
  Python over clever code, and explain networking decisions rather than just making them.
- AI assistance continues beyond the baseline, including implementation, tests, experiments,
  and documentation. Describe that assistance accurately and identify student direction and
  decisions with evidence. Follow the terminology in `docs/ai-use.md`; do not infer manual
  authorship from a contributor's name or describe an unperformed review as completed.

## Layout

- `src/homa_baseline/`: the protocol (`protocol.py` wire format, `sender.py`, `receiver.py`,
  `transport.py` socket + event loop, `config.py`). Spec in `docs/design.md`.
- `experiments/`: Mininet harness. `run_experiment.py` is the entry point; `analyze.py`
  summarizes `results/` directories.
- `tests/`: pytest; `fakes.py` has the fake clock and fake network the protocol tests use.

## Running things

Everything runs in the dev container (Mininet needs Linux and root):

- `docker compose run --rm dev pytest -q`
- `docker compose run --rm dev python3 experiments/smoke_test.py`
- `docker compose run --rm dev python3 experiments/run_experiment.py --transport homa_baseline --out results/homa`
- `docker compose run --rm dev python3 experiments/analyze.py results/homa results/tcp --plot results/compare.png`
- `docker compose run --rm dev ruff check .` / `ruff format .`

Protocol unit tests also run on Windows directly (`python -m pytest`); the transport falls back to
`sendto` without DSCP there.

From Git Bash on Windows, prefix with `MSYS_NO_PATHCONV=1` if a command passes absolute container
paths.

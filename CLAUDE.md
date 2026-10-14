# Project context for AI assistants

CPSC 5590 class project: a simplified Homa transport over UDP, compared against TCP in Mininet.
Read `README.md` and `CONTRIBUTING.md` first.

## Rules

- **Handmade files:** if a file's first line is a `# handmade` comment, do not edit, overwrite,
  move, or delete it. Suggest changes in chat instead. Never add the marker yourself.
- **Frozen baseline:** once the `baseline-v1` tag exists, do not modify `src/homa_baseline/`.
  Improvements go in `src/homa_lite/`.
- **Log notable interactions:** when a session produces code or an explanation worth recording
  (especially one that turned out wrong), offer to add an entry under `docs/ai-log/`.
- The students must understand everything submitted. Prefer small, readable, standard-library
  Python over clever code, and explain networking decisions rather than just making them.

## Running things

Everything runs in the dev container (Mininet needs Linux and root):

- `docker compose run --rm dev pytest -q`
- `docker compose run --rm dev python3 experiments/smoke_test.py`
- `docker compose run --rm dev ruff check .` / `ruff format .`

From Git Bash on Windows, prefix with `MSYS_NO_PATHCONV=1` if a command passes absolute container
paths.

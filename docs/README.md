# Docs

- [`design.md`](design.md): protocol and harness specification, the `homa_lite` changes, and the
  experiment results.
- [`ai-log/`](ai-log/README.md): AI interaction record, one file per entry.
- `figures/`: result figures.
- [`final-comparison/`](final-comparison/tables.md): the 72-run comparison of all four transports.
- [`fast-resend/`](fast-resend/tables.md): fast loss recovery results.
- [`computed-cutoffs/`](computed-cutoffs/tables.md): computed priority cutoff results.
- `incoming-budget/`: incoming budget results, from the [incast sweep](incoming-budget/sweep.md)
  and the other conditions.

## Result tags

Most results were measured on pull request branches that were later squash-merged, so those
commits are not on `main`. Tags keep them available. To see the code behind a result, check out
its tag, for example `git checkout results/final-homa-lite`.

| Tag | Commit | Runs |
| --- | --- | --- |
| `results/final-tcp-and-baseline` | `4b559dc` | Final comparison: TCP and baseline |
| `results/final-homa-lite` | `abab5b8` | Final comparison: `homa_lite` |
| `results/incoming-measurement` | `e10e4db` | Incoming-bytes measurement under incast, no budget |
| `results/incoming-fast-recovery-off` | `0360126` | Incast with fast loss recovery off |
| `results/incoming-budget-sweep` | `3384795` | Incoming budget: incast sweep |
| `results/incoming-budget-conditions` | `d402586` | Incoming budget: no loss, 1% loss, 100 ms RTT |
| `results/fast-resend-first-version` | `ea85142` | Fast loss recovery: off, and the first version with a fixed 200 ms timer |
| `results/fast-resend` | `a02980c` | Fast loss recovery: on |
| `results/computed-cutoffs` | `fdaa9c3` | Computed cutoffs: off and on |

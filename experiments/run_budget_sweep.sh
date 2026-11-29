#!/usr/bin/env bash
# Incoming-budget sweep: homa_lite under 8-sender incast with different max_incoming values,
# plus two alternatives, three workload seeds, two runs each (switch drops vary a lot between
# runs of the same seed, so one run per setting is not enough).
#
#   experiments/run_budget_sweep.sh [OUT_DIR]        (from the repo root, on the host)
#
# Writes OUT_DIR/<setting>/seed<k>_r<n>/ (default OUT_DIR: results/budget). Summarize with:
#   docker compose run --rm dev python3 experiments/budget_report.py results/budget
# 42 runs of about 40 s each, about 30 minutes. Finished runs are skipped.
set -u
OUT=${1:-results/budget}
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are

# Only one batch at a time (see run_final.sh).
mkdir -p "$OUT"
LOCK="$OUT/.batch-lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "another batch is using $OUT (remove $LOCK if none is running)" >&2
  exit 1
fi
trap 'rmdir "$LOCK"' EXIT

INCAST="--transport homa_lite --senders 8 --rate 5 --incast-every 2"
declare -A SETTINGS=(
  [off]=""
  [cap40k]="--homa-config max_incoming=40000"
  [cap60k]="--homa-config max_incoming=60000"
  [cap80k]="--homa-config max_incoming=80000"
  [cap120k]="--homa-config max_incoming=120000"
  [overcommit2]="--homa-config overcommit=2"
  [autocutoffs]="--auto-cutoffs"
)

for run in 1 2; do
  for seed in 1 2 3; do
    for setting in off cap40k cap60k cap80k cap120k overcommit2 autocutoffs; do
      dir="$OUT/$setting/seed${seed}_r$run"
      if [ -f "$dir/summary.json" ]; then
        echo "skip $dir"
        continue
      fi
      echo "=== $(date +%H:%M:%S) $setting seed $seed run $run"
      # shellcheck disable=SC2086  # the option strings are meant to split
      docker compose run --rm -T dev python3 experiments/run_experiment.py \
        $INCAST ${SETTINGS[$setting]} --seed "$seed" --out "$dir" 2>&1 |
        grep -E "^sent|Traceback|Error:" | grep -v sch_htb || true
    done
  done
done
echo "done"

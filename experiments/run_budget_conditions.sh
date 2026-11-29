#!/usr/bin/env bash
# The incoming budget and its alternative outside incast: homa_lite with no budget, a 40 KB
# budget, and overcommit 2, in the no-loss, 1% loss and 100 ms RTT conditions of the final
# comparison, three workload seeds, one run each.
#
#   experiments/run_budget_conditions.sh [OUT_DIR]        (from the repo root, on the host)
#
# Writes OUT_DIR/<condition>/<setting>/seed<k>_r1/ (default OUT_DIR: results/budget_conditions).
# Summarize each condition with:
#   docker compose run --rm dev python3 experiments/budget_report.py results/budget_conditions/base
# 27 runs of about 40 s each, about 18 minutes. Finished runs are skipped.
set -u
OUT=${1:-results/budget_conditions}
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are

# Only one batch at a time (see run_final.sh).
mkdir -p "$OUT"
LOCK="$OUT/.batch-lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "another batch is using $OUT (remove $LOCK if none is running)" >&2
  exit 1
fi
trap 'rmdir "$LOCK"' EXIT

declare -A CONDITIONS=(
  [base]=""
  [loss1]="--loss 1"
  [rtt100]="--delay 25ms"
)
declare -A SETTINGS=(
  [off]=""
  [cap40k]="--homa-config max_incoming=40000"
  [overcommit2]="--homa-config overcommit=2"
)

for seed in 1 2 3; do
  for cond in base loss1 rtt100; do
    for setting in off cap40k overcommit2; do
      dir="$OUT/$cond/$setting/seed${seed}_r1"
      if [ -f "$dir/summary.json" ]; then
        echo "skip $dir"
        continue
      fi
      echo "=== $(date +%H:%M:%S) $cond $setting seed $seed"
      # shellcheck disable=SC2086  # the option strings are meant to split
      docker compose run --rm -T dev python3 experiments/run_experiment.py \
        --transport homa_lite ${CONDITIONS[$cond]} ${SETTINGS[$setting]} --seed "$seed" \
        --out "$dir" 2>&1 | grep -E "^sent|Traceback|Error:" | grep -v sch_htb || true
    done
  done
done
echo "done"

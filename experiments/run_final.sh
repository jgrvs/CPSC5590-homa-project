#!/usr/bin/env bash
# Final comparison: every transport in every condition, three workload seeds.
#
#   experiments/run_final.sh [OUT_DIR]        (from the repo root, on the host)
#
# Runs each experiment in the dev container and writes
# OUT_DIR/<condition>/<transport>/seed<k>/ (default OUT_DIR: results/final).
# Summarize with:
#   docker compose run --rm dev python3 experiments/final_report.py results/final
# 72 runs of about 40 s each, about 45 minutes in all. Finished runs (those with a
# summary.json) are skipped, so an interrupted batch can be restarted.
set -u
OUT=${1:-results/final}
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths as they are

# Only one batch at a time: two batches would share the machine and write into the same
# run directories, and both the timing and the files would be wrong.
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
  [loss3]="--loss 3"
  [incast8]="--senders 8 --rate 5 --incast-every 2"
  [rtt100]="--delay 25ms"
  [rtt100_loss1]="--delay 25ms --loss 1"
)
declare -A TRANSPORTS=(
  [tcp]="--transport tcp"
  [tcp_permsg]="--transport tcp --tcp-mode per-message"
  [homa_baseline]="--transport homa_baseline"
  [homa_lite]="--transport homa_lite"
)

for seed in 1 2 3; do
  for cond in base loss1 loss3 incast8 rtt100 rtt100_loss1; do
    for t in tcp tcp_permsg homa_baseline homa_lite; do
      dir="$OUT/$cond/$t/seed$seed"
      if [ -f "$dir/summary.json" ]; then
        echo "skip $dir"
        continue
      fi
      echo "=== $(date +%H:%M:%S) $cond $t seed $seed"
      # shellcheck disable=SC2086  # the option strings are meant to split
      docker compose run --rm -T dev python3 experiments/run_experiment.py \
        ${TRANSPORTS[$t]} ${CONDITIONS[$cond]} --seed "$seed" --out "$dir" 2>&1 |
        grep -E "^sent|Traceback|Error" || true
    done
  done
done
echo "done"

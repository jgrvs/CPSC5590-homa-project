# Contributing

## Workflow

- `main` stays runnable: `pytest` and `experiments/smoke_test.py` pass.
- Work on a short-lived branch (`josiah/grant-timeouts`, `alireza/tcp-workload`) and open a pull
  request. No direct pushes to `main`.
- CI must pass before merging: `lint-and-test` (ruff + pytest) and `mininet-smoke` (the smoke
  test in the dev container).
- Approval is not required; the author merges their own PR once CI is green. Squash merge only.
- Request a review from your partner when the change touches protocol behavior, the shared
  experiment harness, or numbers that go in the report. Anyone can comment on any PR.
- Review comments must be resolved before merging. Fix the issue, or reply and resolve if you
  disagree, but don't merge past an open thread.
- Both of us must be able to explain all submitted code, so skim each other's merged PRs
  periodically even when no review was requested.

The rules are defined in `.github/rulesets/main.json`. To (re)apply them:

```bash
gh api -X POST repos/jgrvs/CPSC5590-homa-project/rulesets --input .github/rulesets/main.json
```

## Baseline vs. improved code

The report compares an AI-generated working baseline with the improved system, so both must stay
runnable side by side. AI assistance continues during extensions; the student contribution must
be demonstrated through understanding, investigation, decisions, validation, and improvements.
See [AI assistance and student contributions](docs/ai-use.md).

1. The initial working version goes in `src/homa_baseline/`. Document any initial corrections
   and the AI assistance used before freezing it. Entry 0003 records those corrections for the
   existing baseline. The reference tag is:
   ```bash
   git tag baseline-v1 && git push origin baseline-v1
   ```
2. After the tag, `src/homa_baseline/` is frozen for comparison. Document its remaining
   limitations and implement protocol fixes and extensions in `src/homa_lite/`.
3. Extend it through the existing subclass hooks in `src/homa_lite/`, preserving the baseline.
4. Experiments take the implementation as a parameter so the same workload runs against
   `homa_baseline`, `homa_lite`, and TCP.

## AI interaction record

Whenever an AI session produces something notable (code that worked, code that failed, a wrong
explanation, a design we rejected), add an entry under `docs/ai-log/` using the
[template](docs/ai-log/TEMPLATE.md). Do it at the time; reconstructing prompts later is painful.
Failures are the most useful entries, since the report needs a "Limitations of AI" section backed
by evidence.

Distinguish what AI produced from what a student requested, checked, corrected, or decided.
Preserve original prompts and results; label paraphrases and retrospective summaries. Do not
replace requests for AI-generated code with wording that implies manual authorship.

## Measurements

- Scripts in `experiments/` write to `results/` (git-ignored). Commit the script and its
  parameters, not the raw output.
- Figures and tables that go into the report are copied to `docs/report/` and committed.
- Record the topology parameters and the commit hash with every result.

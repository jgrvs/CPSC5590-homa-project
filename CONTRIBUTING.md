# Contributing

## Workflow

- `main` stays runnable: `pytest` and `experiments/smoke_test.py` pass.
- Work on a short-lived branch (`josiah/grant-timeouts`, `alireza/tcp-workload`) and open a pull
  request. The other partner reviews before merging. Both of us must be able to explain all
  submitted code, so the review is where that happens.
- CI runs `ruff check` and `pytest` on every push and pull request.

## Baseline vs. improved code

The report has to compare the AI-generated baseline with our improved system, so both must stay
runnable side by side.

1. The AI-generated first version goes in `src/homa_baseline/`. Commit it as produced (only the
   changes needed to make it start), then tag it:
   ```bash
   git tag baseline-v1 && git push origin baseline-v1
   ```
2. After the tag, `src/homa_baseline/` is frozen. Do not fix bugs there; the bugs are the data.
3. Copy it to `src/homa_lite/` and do all further work there.
4. Experiments take the implementation as a parameter so the same workload runs against
   `homa_baseline`, `homa_lite`, and TCP.

## Hand-written vs. AI-written code

A file whose first line is a `# handmade` comment was written by hand by one of us.

- AI tools may read those files and suggest changes in chat, but must not edit them.
- Only add the marker to a file you wrote yourself, and never to an AI-generated file.
- If AI later contributes to a handmade file, the author removes the marker.

Commits that include AI-written code carry a `Co-Authored-By` trailer for the tool, which makes
`git log` a second record of what came from where.

## AI interaction record

Whenever an AI session produces something notable (code that worked, code that failed, a wrong
explanation, a design we rejected), add an entry under `docs/ai-log/` using the
[template](docs/ai-log/TEMPLATE.md). Do it at the time; reconstructing prompts later is painful.
Failures are the most useful entries, since the report needs a "Limitations of AI" section backed
by evidence.

## Measurements

- Scripts in `experiments/` write to `results/` (git-ignored). Commit the script and its
  parameters, not the raw output.
- Figures and tables that go into the report are copied to `docs/report/` and committed.
- Record the topology parameters and the commit hash with every result.

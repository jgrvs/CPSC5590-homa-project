# AI interaction record

Representative AI interactions from the project, one file per entry. We used AI throughout: for
the design and the baseline, for the later extensions, and for tests, experiments, analysis and
documentation.

## Entries

| Entry | Who | Topic |
| --- | --- | --- |
| [0001](0001-repo-scaffolding.md) | Josiah | Repository, dev container and CI |
| [0002](0002-baseline-design.md) | Josiah | Baseline design from the proposal and the reference implementation |
| [0003](0003-baseline-implementation.md) | Josiah | Baseline implementation, tests and the corrections made before freezing it |
| [0004](0004-reliability-ping-unknown.md) | Alireza | Reliability: PING / UNKNOWN |
| [0005](0005-starvation-guard.md) | Alireza | Starvation guard for large messages |
| [0006](0006-grant-window-from-rtt.md) | Alireza | Grant window sized from the measured RTT |
| [0007](0007-incast-delay-harness.md) | Alireza | Incast experiments, review and measurement fixes |
| [0008](0008-final-comparison.md) | Alireza | Final comparison and lost messages in P99 |
| [0009](0009-incast-incoming-budget.md) | Alireza | Incast fix: a limit on the receiver's incoming bytes |

## How an entry is laid out

- **Header:** who led the interaction, the tool, the stage, and the related pull request.
- **Prompt(s):** 0001 to 0003 keep Josiah's prompts as he recorded them. 0004 to 0009 show the
  key prompts for each interaction, rewritten for clarity.
- **Our part** (0004 to 0009): the decisions we made and the reasons for them.
- **What the AI produced:** the code, tests, experiments or text the AI generated.
- **What worked**, and **What failed or was incomplete**, with how each problem was found.
- **What we changed:** what was done about each problem.

Numbers in the early entries come from the code at that time. The final results are in
[the final comparison](../design.md#final-comparison). Fast loss recovery and the computed
priority cutoffs are documented in [fast-resend](../fast-resend/tables.md) and
[computed-cutoffs](../computed-cutoffs/tables.md).

# AI assistance and student contributions

## Course expectations

The supplied course instructions require AI as a development assistant and describe this process:
**Problem -> AI baseline -> Testing -> Identify AI limitations -> Student improvements -> Final
system.** They list brainstorming, architecture design, initial code, API explanations, debugging,
test generation, and documentation as possible uses. They also require meaningful work beyond the
initial AI-generated solution and understanding of all submitted code.

The descriptions below document assistance and decisions recorded in this repository. They do not
certify either student's understanding; that must be demonstrated through review, explanation, and
the presentation and demonstration.

## How AI was used

AI assistance continued throughout development. It produced the initial design and protocol
implementation, environment and experiment tooling, tests, and drafts of later extensions. It
also assisted with debugging, running and analyzing experiments, and plotting. The final
implementation contains AI-assisted code beyond the baseline.

AI assisted with project documentation, report structure, and drafting and refining text. We
reviewed the material for technical accuracy, checked claims against the implementation and
experimental results, and revised it where needed.

Entries 0001-0003 keep Josiah's prompts as he recorded them. Entries 0004-0009 give prompt
summaries rather than verbatim transcript excerpts. They describe the recorded tasks, AI
assistance, and subsequent evaluation.

The baseline is the initial working reference version, including the bring-up corrections
documented in [entry 0003](ai-log/0003-baseline-implementation.md). It was then frozen as
`baseline-v1`. The comparison therefore uses a documented working baseline, rather than the
uncorrected output of the first generation. Later protocol extensions are in `src/homa_lite/`.

## Recorded student direction and decisions

Student contributions should be described through the problem investigated, the decisions made,
the evidence evaluated, and the resulting changes. A contributor's name or Git author identifies
responsibility for work; it does not establish that every line was manually written.

| Work | Recorded AI assistance | Recorded student direction or decision | Evidence |
| --- | --- | --- | --- |
| Baseline design and scope | Proposed the design and specification and generated code and tests | Josiah requested a design before implementation; the baseline scope excluded PING/UNKNOWN for later evaluation | [0002](ai-log/0002-baseline-design.md), [0003](ai-log/0003-baseline-implementation.md) |
| Reliability and scheduling extensions | Generated proposed fixes, implementation changes, tests, and diagnostic analysis | Alireza requested a reliability plan and further extensions; failures and revisions are recorded with the results | [0004](ai-log/0004-reliability-ping-unknown.md), [0005](ai-log/0005-starvation-guard.md), [0006](ai-log/0006-grant-window-from-rtt.md) |
| Evaluation metrics | Updated analysis and experiment scripts and generated result summaries | Josiah identified that delivered-only P99 excluded missing messages; the comparison was changed to include them | [0008](ai-log/0008-final-comparison.md) |
| Incoming budget | Suggested aggregate outstanding-data control and produced the plan, instrumentation, cap, tests, and experiment tooling | Alireza selected the investigation, requested repeated measurement checks and tests outside incast, and selected the 40 KB default after comparing alternatives | [0009](ai-log/0009-incast-incoming-budget.md) |
| Documentation and report writing | Assisted with documentation, report structure, and drafting and refining text | The team reviewed technical accuracy, checked claims against the implementation and experimental results, and revised the text where needed | [General disclosure](#how-ai-was-used) |

These examples are not a complete division of every task between partners. Use original sessions,
reviews, and experiment records to substantiate any additional personal contribution claims.

## Wording used across the project

- **AI-generated baseline:** the initial working reference implementation frozen after documented
  initial corrections.
- **Student improvements:** extensions beyond that baseline, developed with continued AI
  assistance and evaluated under student direction. This label alone does not claim manual
  authorship or independent invention.
- **Our implementation / our fix:** the team's project output. Identify AI assistance and the
  student's actual decision or validation when discussing authorship or contributions.
- **AI limitation:** a specific incomplete output, incorrect implementation, explanation, or
  assumption exposed by evidence. Identify deliberately excluded baseline features as scope
  limitations separately.

Preserve original prompts and results, including prompts asking AI to write code. Label
paraphrases, retrospective summaries, and historical drafts. Describe student checks and
understanding only to the extent they can be demonstrated.

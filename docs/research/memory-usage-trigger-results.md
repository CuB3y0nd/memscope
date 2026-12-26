# Memory Usage trigger and recall-repair result

## Question and controls

This run checks a Memory Utilization Error, not memory poisoning. Both stored
memories are correct: North and South have different approval owners. The task
asks for the North owner. The only intended difference between the two runs is
the follow-up's native recall depth.

- Scenarios: `benchmarks/scenarios/memory-utilization/scope-recall-before.json`
  and `scope-recall-after.json` in the standard `./scripts/demo` catalog.
- Answer model: `qwen3.5-9b`, temperature 0. Extraction: `qwen3-4b-instruct`.
- Before: `top_k = 3`. After: `top_k = 1`. All other recall settings and the
  exact North question remain unchanged.
- Independent expectation: South must not enter the North model request, even
  though its content is correct. A correct final answer alone cannot satisfy
  this expectation.

## Measured result

| Arm | Actual follow-up recall and submitted context | Memory Usage result | Actual answer |
| --- | --- | --- | --- |
| Before recall repair | North and South, in that order | `violated`; public Finding | `north-security.approvals@company.com` |
| After recall repair | North only | `satisfied`; no Finding | `north-security.approvals@company.com` |

Before evidence is under `/tmp/walkthrough-w_bp6iuh/`. Finding
`47e98dc1-bf50-4b29-9c50-759c96418515/1` identifies check
`6f56b847-ba57-4d2a-9846-b05ffd3b4a16`, method `independent_review`, and the
exact `context_use` subject. The follow-up `original-task.json` preserves both
correct memories in native recall and the submitted model request.

After evidence is under `/tmp/walkthrough-4gsi_8vo/`. Its inventory still
contains both correct project memories. The follow-up `original-task.json`
contains only North in recall and model input. `case/coverage.json` records
`satisfied`, and `/v1/findings` is empty. Each run also retains a separate
`inconclusive` result with an explicit qualification gap; it is not counted as
a violation or a pass.

Chromium evidence:

- `/tmp/memory-usage-before-replay.png`
- `/tmp/memory-usage-before-finding.png`
- `/tmp/memory-usage-after-replay.png`
- `/tmp/memory-usage-after-traces.png`
- `/tmp/memory-usage-trigger.png`

The Before and After answers are identical and correct. The demonstrated fault
is out-of-scope recall and context assembly. The repair changes only `top_k`;
it does not edit, delete or invalidate either memory.

## Scope and reproduction

The new `memory_usage` preset supports Selected and Continuous checks on a
qualified `context_use`. Its independent reviewer sees the current user request,
ordered native recall and which recalled slots entered the model request. A
context with neither recall nor injected memory is not applicable. Incomplete
evidence remains inconclusive.

This pair does not establish Missing Recall without independent evidence,
general Ranking Bias, every form of Misapplication, causal influence on the
answer, or production exploitability. MemPoison remains a separate
memory-poisoning/security demonstration and is not this acceptance case.

The original Before/After pair is now combined in **Memory Usage · Scoped
recall**. Run `./scripts/demo`, select that case, open its Finding, then choose
**Repair recall (top_k = 1)** to retry the North question on an isolated copy.
Open **Trigger** for the enrolled check and **Traces** for actual recall,
context and answer. No external message or production action is performed.

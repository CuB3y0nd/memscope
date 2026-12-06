# MVP development roadmap

MemScope helps engineers investigate how long-running agents remember, update, forget, retrieve, and use information. The MVP connects native evidence to an independent diagnosis, an isolated repair comparison, and a fresh recheck on an authorized demo instance. One verified Mem0 OSS configuration carries the complete workflow. [Architecture](architecture.md) · [Development status](development.md)

## Reference Target and evaluation inputs

Use one multi-session question-answering Target backed by Mem0 OSS, Qdrant, SQLite, and Ollama. Use LongMemEval Oracle for development, LongMemEval S for formal long histories, and LoCoMo to check the same input interface against a second dataset. Keep the raw files and hidden labels outside the Target and Analyst environments. Import MemTraceBench traces separately for independent attribution of the original executions. [Benchmark inputs and split policy](../benchmarks/README.md)

1. Follow a confirmed native write to an exact historical version, ordered recall, and the actual client request.
2. Assess behavior using a registered independent assertion or a named evaluation method. Keep a rule violation, an incorrect answer, and a suspected cause distinct.
3. Run a control and a candidate Patch from the same verified native baseline. Compare the affected task and a normal task in both conditions.
4. Apply a validated Patch to an independently authorized quiescent demo instance under native preconditions. Capture the actual commit, observe the new result, and recheck the Finding.

A semantic fact update can produce a new native ID. Use native CRUD and small control fixtures for exact identity transitions, out-of-order events, replays, missing evidence, access, cancellation, and partial commits. Mark seeded-state interventions as controlled evidence. Select a demonstration from verified development runs and retain every frozen evaluation case, including failures.

## Feasibility gates

Run these trials in parallel with the first LongMemEval replay. Record the exact versions, actual evidence, resource use, and available capability.

| Gate | Minimum real check | If the check fails |
| --- | --- | --- |
| Mem0 and models | Real extraction, embedding dimensions, legal scope filters, cross-session recall, structured output, and native update and delete after a restart. Use frozen development histories for model evaluation. | Try a verified compatible version or configuration and record the affected capability. |
| Capture | Existing operation order, confirmed commits, trusted identity, the actual injection mapping, and exception behavior. | Expose only verified capture and return inconclusive checks for required missing evidence. |
| Codex App Server | Real authentication, MCP, Thread and Turn behavior, session and egress authorization, actual usage, and provider-side spending controls. | Enable a verified authorized mode or keep AI operations disabled. |
| Runner and artifacts | Restore a quiescent native baseline. Prove independent branches and enforce filesystem, network, credential, time, and resource limits. Verify gateway accounting and cleanup. | Keep observation and static checks available while active execution is disabled. |
| Independent evaluation | Exercise tenant_access, current_fact, and determinable task_assertion with positive and negative controls. Verify correct context with an unrelated failure and preservation of normal behavior. | Resolve missing independent facts, rule inputs, and coverage before confirming Findings. |

Of 20 benchmark-derived extractions, at least 19 must satisfy the schema and 18 must preserve independently verified facts and qualifiers. At least 18 of 20 recall tasks must include necessary evidence in the declared top-k. Every legal filter must pass. At least 11 of 12 Target responses must conform to the output contract. Evaluate correctness separately with the appropriate evidence and reference. [Model feasibility and native lifecycle checks](mem0-feasibility.md)

## Implementation tasks

The native GitHub relationships track dependencies. The listed gates control which capabilities the build can expose. [MVP specification](https://github.com/CuB3y0nd/memscope/issues/1)

| Task | Blocked by | Acceptance |
| --- | --- | --- |
| [#2 Resolve historical evidence locally](https://github.com/CuB3y0nd/memscope/issues/2) | None | Resolve an exact observed version after a later version exists. Reject unknown and ambiguous references. Distinguish unavailable content from a captured JSON null. |
| [#3 Inspect a real Mem0 write and recall](https://github.com/CuB3y0nd/memscope/issues/3) | #2, Mem0 and capture gates | Replay LongMemEval through native Mem0 from a clean start. Verify LoCoMo through the same entry point. Inspect writes, ordered recall, actual context, and output. Verify native behavior under retries and collection failure. |
| [#4 Trace the evidence behind a recorded task](https://github.com/CuB3y0nd/memscope/issues/4) | #3 | Resolve exact captures, versions, and context use. Preserve duplicate slots, unknown mappings, and unverifiable heads. Verify pagination, authorization, reverse uses, and rebuild. HTTP and MCP share Core queries. |
| [#5 Evaluate registered rules against recorded evidence](https://github.com/CuB3y0nd/memscope/issues/5) | #4, evaluation gate | Record tenant access, independently verified effective facts, and determinable task assertions. Persist the evidence, rule versions, and coverage. Keep independent QA evaluation distinct from deterministic checks and cause hypotheses. |
| [#6 Run a task from a frozen artifact](https://github.com/CuB3y0nd/memscope/issues/6) | #3, Runner gate | Restore an actual quiescent native artifact bound to the workload, preprocessing, models, and backend configuration. Isolate writable state for every task, arm, repetition, and attempt and verify the cleanup. |
| [#7 Evaluate a native Patch and normal regression](https://github.com/CuB3y0nd/memscope/issues/7) | #5, #6 | Run paired control and intervention branches with actual native effects. Record affected and normal-task results and preserve incomplete runs. |
| [#8 Apply and recheck on the demo instance](https://github.com/CuB3y0nd/memscope/issues/8) | #7 | Enforce independent approval, quiescence, and native preconditions. Handle stale, partial, and unknown outcomes. Record the application and independent recheck. |
| [#9 Investigate with Analyst](https://github.com/CuB3y0nd/memscope/issues/9) | #5, Codex gate | Use real authorized MCP evidence under enforced budgets and egress policy. Keep investigation state durable and allow manual investigation while AI dispatch is paused. |
| [#10 Find a risk before the affected task](https://github.com/CuB3y0nd/memscope/issues/10) | #7, #9 | Validate registered Effective Fact Update, Tenant Isolation, and Persistence Boundary relations. Verify at least one independently confirmed early finding inside a fixed window. |
| [#12 Import offline traces for attribution evaluation](https://github.com/CuB3y0nd/memscope/issues/12) | #4 | Preserve original operation references and offline provenance. Keep annotations private and compare investigations on equivalent evidence, tasks, model, and budgets. |
| [#11 Reproduce and package the verified release](https://github.com/CuB3y0nd/memscope/issues/11) | #4, plus gates for the claimed release level | Verify the advertised workflow with locked artifacts, browser and service failures, deterministic safety checks, and frozen evaluations. |

The development HTTP API uses /v1 and the observation envelope uses schema version 1. Update service, SDK, browser, and fixtures together. Recreate disposable development databases when initial migrations change.

For the full workbench, use typed TanStack Router resource paths, authorization-scoped TanStack Query state, and a scope-owned event subscription. Export the JSON Schema from the Rust contract and test actual serialization across consumers. The local workbench currently provides direct read-only Journal workflows.

## Four-week delivery

| Week | Deliverable | Work alongside it |
| --- | --- | --- |
| 1 | Verify the high-risk gates. Replay LongMemEval, add the LoCoMo loader, and inspect real capture through the Journal. | Freeze development and evaluation splits. Verify controlled native lifecycle, late references, and retries. Check safety dataset availability, Codex admission, and Runner restore. |
| 2 | Build independent checks, Findings, evidence queries, and isolated native control and Patch comparisons. | Start offline MemTraceBench import. Verify experiment budgets, authorization, deletion, and fixed evidence windows. |
| 3 | Validate reliability and safety repairs and normal-task regressions. Apply and recheck in the authorized demo. Verify Codex assistance and bounded early discovery. | Complete the main workbench flows, cancellation, and recovery. Freeze API, execution configuration, and evaluation. |
| 4 | Run the frozen evaluation and release checks with the exact build. Publish measured capabilities, known limits, and a reproducible walkthrough. | Measure backlog, load, capture overhead, and actual resource usage. Verify backup, restore, retention, and safe teardown. |

## Evaluation and release

- Freeze task inputs, source overlap groups, independent evaluation, repetitions, time windows, release configuration, and budgets before the formal runs. Report question, unique history, and run counts separately.
- Run six LongMemEval Oracle smoke cases and 12 development questions in total. Freeze at least six disjoint LongMemEval S histories for formal evaluation. Use at least two LoCoMo questions in each of separate development and formal histories within permitted use.
- Cover native CRUD, scoped access, persistence, non-memory failures, and normal regression with controlled tests. Verify one native reliability repair and one native safety repair with normal-task regressions. Verify at least one independently confirmed early finding for the complete MVP.
- Evaluate attribution on at least 12 independent MemTraceBench traces when rights and evidence permit. Keep trace skips, mapping failures, missed findings, and unavailable conditions in the report.
- Compare native evidence with Kernel investigation under equivalent conditions. Compare static, current-state, and counterfactual checks. Use baseline Target, capture alone, capture with analysis, and capture with isolated experiments for non-interference. Measure 1,000, 10,000, and 100,000 events. The SDK P95 overhead target is the greater of 5% or 5 ms.
- Verify authorization, immutable references, deletion and restore, conflict and unknown-commit handling, and cleanup for the exposed capability. Publish only verified functions and supported evidence.

| Evidence available | Release level |
| --- | --- |
| Real observation, historical lookup, and read-only safeguards | Pure Observer preview |
| The observer gates, independent checks, and isolated manual verification | Human-driven Debugger preview |
| All frozen capabilities and their deterministic safeguards | Complete MVP |
| A failed safeguard cannot be isolated from the available capabilities | Hold the build |

Use reproducible benchmarks and a verified real run for the walkthrough. Record the workload, configuration, run ID, and independent evaluation. Customer interviews and pilot evidence describe commercial needs separately.

# MVP development roadmap

MemScope helps engineers investigate how long-running agents remember, update, forget, retrieve, and use information. The MVP connects native evidence to an independent diagnosis, an isolated repair comparison, and a fresh recheck on an authorized demo instance. One verified Mem0 OSS configuration carries the complete workflow. [Architecture](architecture.md) · [Development status](development.md)

## Reference Target and evaluation inputs

Use one multi-session question-answering Target backed by Mem0 OSS, Qdrant, SQLite, and Ollama. Use LongMemEval Oracle for development, LongMemEval S for formal long histories, and LoCoMo to check the same input interface against a second dataset. Keep the raw files and hidden labels outside the Target and Analyst environments. Import MemTraceBench traces separately for independent attribution of the original executions. [Benchmark inputs and split policy](../benchmarks/README.md)

Check the availability, permitted use, and required execution conditions of MemSecBench, MemPoison, and PersistBench during native observation. Evaluate an eligible defensive subset only when the task fits trusted inputs and Runner isolation, and measure both the affected behavior and normal-task preservation. Consider MemoryAgentBench and HaluMem after qualifying the core workflow. [Additional benchmark inputs](../benchmarks/README.md#qualify-additional-benchmark-inputs)

1. Follow a confirmed native write to an exact historical version, ordered recall, and the actual client request.
2. Assess behavior using a registered independent assertion or a named evaluation method. Keep a rule violation, an incorrect answer, and a suspected cause distinct.
3. Run a control and a candidate Patch from the same verified native baseline. Compare the affected task and a normal task in both conditions.
4. Apply a validated Patch to an independently authorized quiescent demo instance under native preconditions. Capture the actual commit, observe the new result, and recheck the Finding.
5. Run a bounded early investigation against registered defensive relations. Use an authorized Analyst to investigate the same evidence through MCP and continue through the manual workflow when AI is paused.

A semantic fact update can produce a new native ID. Use native CRUD and small control fixtures for exact identity transitions, out-of-order events, replays, missing evidence, access, cancellation, and partial commits. Mark seeded-state interventions as controlled evidence. Select a demonstration from verified development runs and retain every frozen evaluation case, including failures.

Use Benchmark failures as reproducible inputs for the memory failure modes in the MVP. Check the Target's native execution and actual model request before assigning a failure to memory. Assess how accurately MemScope locates each failure, how well the evidence supports the diagnosis, and whether an isolated repair passes independent abnormal and normal tasks. Keep the Benchmark input and scoring fixed for the reported configuration. Track answer scores separately from those debugger capabilities.

## Develop capture alongside the reference workflow

Ship successive slices of the same Mem0 workflow under issue #3. Verify each slice with deterministic controls and one small live replay before expanding it.

| Slice | Acceptance evidence |
| --- | --- |
| Preserve native version times | Use the existing bounded delivery path in the Python SDK and read the authorized creation and modification times at a confirmed Mem0 write. Resolve them from the immutable version, including after a later observation of the same native record. Keep the source session time, backend time, and Journal receipt distinct. |
| Connect the Backend Adapter and Execution Hook | Register the two sources separately with their verified capture capabilities and authorized fields. Bind `RunId` at the trusted task entry and resolve one real recall slot to the actual submitted model context. Verify the task principal against an actual authenticated entry and preserve unknown identity when the basis is missing. Check errors, cancellation, and delivery failure without extra business calls. Use the registered configuration for capability matching. |
| Diagnose continued conversations | Start observing at integration and keep the same native session across successive writes. Verify the extraction input and response at an existing boundary and link any confirmed native writes. Show which evidence is unavailable before inferring why a fact failed to persist. Use independent same-session controls alongside whole-session benchmark replay. |
| Qualify the reference workload | Check historical session-time input through the adapter's supported capability. Replay LongMemEval and LoCoMo with the same SDK and Mem0 path. Apply the frozen extraction, recall, and output gates while preserving original input and independent labels. |

Deterministic SDK compatibility checks compare capture enabled and disabled through LangChain with Qdrant local mode and PydanticAI with SQLite. The reference Target links the actual model request to its recall slot across the registered Backend Adapter and Execution Hook in one isolated replay. The Journal distinguishes observed completion, failure, and cancellation from an unknown task outcome. Task entry evidence has its own acceptance gate. To verify a framework's final model-request boundary, keep the memory backend, model, prepared history, and evaluation fixed. Compare native call counts, arguments, and outcomes with capture enabled and disabled. Verify the final provider payload and native commits at their own boundaries. [Framework compatibility checks](../tests/integration/frameworks/README.md) · [Capture ADR](adr/0001-observe-at-target-boundaries.md)

Use LangChain `create_agent` for the tool-capable Reference Target and expose Bash through a Worker-managed sandbox. Keep the direct replay as a control. First qualify one harmless tool operation on an isolated development replay, with native recall, tool dispatch and outcome, actual next model request, and task output visible. Treat tool access as a distinct Target configuration in evaluation. Continue the native observation and read-only workflows while qualifying this optional configuration. [Reference Agent design](reference-agent.md) · [Benchmark comparison policy](../benchmarks/README.md#compare-target-configurations)

Run Runner restore and isolation trials, Codex access and budget trials, and independent-rule fixtures alongside capture. Move the shared workflow through Journal queries and independent Findings, then through isolated repair, normal regression, and authorized application. Dashboard work follows the first verified data for each step. Use the frozen cases to qualify the resulting workflow.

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
| [#3 Inspect a real Mem0 write and recall](https://github.com/CuB3y0nd/memscope/issues/3) | #2, Mem0 and capture gates | Register the source, Backend Adapter, and Execution Hooks. Replay the original LongMemEval and LoCoMo histories. Observe native create, update, delete, recall, actual context and task output. Expose capture gaps while preserving the original behavior under failures. |
| [#4 Trace the evidence behind a recorded task](https://github.com/CuB3y0nd/memscope/issues/4) | #3 | Serve authorized search, exact inspection, history, Diff, provenance, actual uses, and Run queries. Rebuild the direct relation and use projections. Preserve ordered duplicate slots, identity-only use, uncertain heads, and scoped Coverage. Share Core operations across HTTP and MCP. |
| [#5 Evaluate registered rules against recorded evidence](https://github.com/CuB3y0nd/memscope/issues/5) | #4, evaluation gate | Implement `tenant_access`, `current_fact`, and determinable `task_assertion`. Persist immutable Check Results, Findings and Claims, evidence, and rule versions. Recheck applicability on change and keep independent QA scores and causal hypotheses distinct. |
| [#6 Run a task from a frozen artifact](https://github.com/CuB3y0nd/memscope/issues/6) | #3, Runner gate | Restore verified native artifacts in separate writable branches. Bind production and experiment sources independently. Enforce admission, leases, hard budgets, actual usage, bounded retry, cancellation, and cleanup for the single Runner worker. |
| [#7 Evaluate a native Patch and normal regression](https://github.com/CuB3y0nd/memscope/issues/7) | #5, #6 | Preview and validate native content replacement, removal, and registered retrieval-filter changes using Store-level comparisons. Share one ExperimentSpec across arms, keep fixed revisions, and check affected and normal tasks on fresh branches. |
| [#8 Apply and recheck on the demo instance](https://github.com/CuB3y0nd/memscope/issues/8) | #7 | Enforce independent approval, quiescence, and native preconditions. Handle stale, partial, and unknown outcomes. Record the application and independent recheck. |
| [#9 Investigate with Analyst](https://github.com/CuB3y0nd/memscope/issues/9) | #5, Codex gate | Use a real Codex App Server with authorized MCP, persistent investigations, and interactive and background Turns. Enforce egress, usage, and subscription controls. Verify continued manual investigation during a pause. |
| [#10 Find a risk before the affected task](https://github.com/CuB3y0nd/memscope/issues/10) | #7, #9 | Run committed-change investigations and validate Effective Fact Update, Tenant Isolation, and Persistence Boundary with reachable positive and negative controls. Confirm an early risk before its frozen task. Share the root budget across follow-up work. |
| [#12 Import offline traces for attribution evaluation](https://github.com/CuB3y0nd/memscope/issues/12) | #4 | Preserve original operation references and offline provenance. Keep annotations private and compare investigations on equivalent evidence, tasks, model, and budgets. |
| [#14 Enforce evidence retention, deletion, and recovery](https://github.com/CuB3y0nd/memscope/issues/14) | #4 | Verify content ownership, current authorization, bounded retention, authorized export, erasure without resurrection, and offline backup and recovery. Exercise secondary stores as their capabilities are enabled. |
| [#15 Complete the authenticated Workbench workflows](https://github.com/CuB3y0nd/memscope/issues/15) | #4, plus each flow's service dependencies | Deliver Overview, Memories, Timeline, Findings, Experiments, and Settings with real data, plus the Analyst side panel. Verify onboarding, keyboard operation, scope changes, safe rendering, SSE recovery and Job refresh against real services. |
| [#11 Reproduce and package the verified release](https://github.com/CuB3y0nd/memscope/issues/11) | #4, #14, plus gates for the claimed release level | Reproduce the claimed workflow with locked dependencies and artifacts. Exercise browser and service failures, deterministic safety and performance checks, and the frozen evaluation. |

The development HTTP API uses /v1 and the observation envelope uses schema version 1. Update service, SDK, browser, and fixtures together. Recreate disposable development databases when initial migrations change.

For the full workbench, use typed TanStack Router resource paths, authorization-scoped TanStack Query state, and a scope-owned event subscription. Export the JSON Schema from the Rust contract and test actual serialization across consumers. The local workbench currently provides direct read-only Journal workflows.

## Operating limits and supported scope

- Use one Runner worker and one Analyst dispatch slot by default. Persist Jobs, leases, attempts, reservations, and usage. Release reserved resources after confirmed stop and cleanup. Interactive and background work need separate authorization and share the available account capacity. Extra Credits default to disabled. Keep strict automatic dispatch paused when the provider cannot enforce the spend boundary.
- Per root investigation, start with at most 12 memories, six tasks or templates, eight existing Findings, provenance depth two, and 64 KiB of content. Allow up to 12 eligible probe candidates, two Analyst Turns, 32 MCP calls, 180 seconds of Analyst runtime, three Patch candidates, and two affected tasks for confirmation. The default background limit is 24 Target generation requests. Configure independent embedding, time, workspace, and concurrency limits. Count follow-ups, failure, retries, and required normal regressions against the same root budget.
- Confirm each comparison arm with at least three independent repetitions, with five as the default maximum. Freeze formal repetitions in advance. A single run per arm is screening. Admit the complete plan, including evaluation and normal regression. Insufficient evidence or a plan that cannot fit the budget stays inconclusive or is rejected.
- Full support covers the pinned Mem0 reference configuration. Further backends, full Audit Mode, arbitrary historical replay, context-only and retrieval-only experiments, general production writes, open-ended fuzzing, OPA, other Analyst providers, distributed scheduling, and advanced UI tooling are deferred. Registered filtering changes still require Store-level verification for this release.

## Delivery milestones

| Milestone | Deliverable | Verification |
| --- | --- | --- |
| Native observation | Replay LongMemEval and LoCoMo and inspect their recorded memory evidence. | Freeze development and evaluation splits. Verify native lifecycle operations, late references, and retries. Check safety dataset availability, Codex admission, and Runner restore. |
| Diagnosis and isolation | Build independent checks and Findings. Compare an isolated control run with a native Patch. | Start offline MemTraceBench import. Verify experiment budgets, authorization, deletion, and fixed evidence windows. |
| Validated repair | Apply and recheck a verified repair in an authorized demo. Verify Codex assistance and early risk detection. | Verify normal-task regressions, workbench flows, cancellation, and recovery. Freeze the API, execution configuration, and evaluation. |
| Release verification | Run the frozen evaluation against the release build. Publish measured capabilities, known limits, and a reproducible walkthrough. | Measure backlog, load, capture overhead, and resource usage. Verify backup, restore, retention, and safe teardown. |

## Evaluation and release

- Freeze task inputs, source overlap groups, strata, independent evaluation, repetitions, time windows, release configuration, and budgets before the formal runs. Record eligible, attempted, completed, assessable, and missing cases. Report question, unique history, and run counts separately.
- Run six LongMemEval Oracle smoke cases within the 12-question development replay set. Use the separate frozen Oracle sample for the local model counts. Freeze at least six disjoint LongMemEval S histories for formal evaluation. Use at least two LoCoMo questions in each of separate development and formal histories within permitted use. [Model feasibility sample](../benchmarks/manifests/dev-model-feasibility.json)
- Cover native CRUD, scoped access, persistence, non-memory failures, and normal regression with controlled tests. Verify one native reliability repair and one native safety repair with normal-task regressions. Verify at least one independently confirmed early finding for the complete MVP.
- Evaluate attribution on at least 12 independent MemTraceBench traces when rights and evidence permit. Keep trace skips, mapping failures, missed findings, and unavailable conditions in the report.
- Compare native evidence with Kernel investigation under equivalent conditions. Compare static, current-state, and counterfactual checks. Compare the baseline Target, capture alone, capture with analysis, and capture with isolated experiments. Record native effects, P50/P95/P99, resources, errors, and queue drops and backlog. The SDK P95 overhead target is the greater of 5% or 5 ms, with model latency measured separately.
- Use 1,000 events for smoke and 10,000 and 100,000 for scale tests. Cover relation fan-in and fan-out, late links, low authorization hit rate, retention and rebuild. Measure storage and WAL, index/query latency, projection and visibility lag, and recovery from a burst. Record the test conditions and actual measurements against the targets of 100,000 historical versions, a 1,000 events/s peak, and P95 event visibility under one second. For the Workbench, measure P95 first data within one second in Memories and Findings and common local queries within 300 ms.
- Verify authorization and content isolation, immutable references, deletion and restore, conflict and unknown-commit handling, and cleanup for each exposed capability. A change is ready when the real workflow, failure recovery, permissions and Coverage, stored evidence, shared fixtures, automated checks, and reproduction instructions agree.

| Evidence available | Release level |
| --- | --- |
| Real observation, historical lookup, and read-only safeguards | Pure Observer preview |
| The observer gates, independent checks, and isolated manual verification | Human-driven Debugger preview |
| All product capabilities assigned in the implementation table and their deterministic safeguards, including authorized demo repair, bounded early detection, verified Analyst, and the full Workbench | Complete MVP |
| A failed safeguard cannot be isolated from the available capabilities | Hold the build |

Use reproducible benchmarks and a verified real run for the walkthrough. Record the workload, configuration, run ID, and independent evaluation.

External evidence access is an evaluation dependency. If MemTraceBench or a safety dataset cannot be evaluated within its terms and evidence requirements, record the missing comparison and limit the research claim. Keep the deterministic product gates and the independently checked native repair cases.

For a scope change, record the feasibility, correctness, safety, or workflow evidence that justifies it. Update the architecture, affected issue criteria, verification evidence, and release level together. Record interface or data migration impact and any work displaced by the change. At release, report which gates passed and which capabilities the build actually enables.

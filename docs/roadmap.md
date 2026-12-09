# MVP development roadmap

MemScope helps engineers investigate how long-running agents remember, update, forget, retrieve, and use information. The MVP connects native evidence to an independent diagnosis, an isolated repair comparison, and a fresh recheck on an authorized demo instance. One verified Mem0 OSS configuration carries the complete workflow. [Architecture](architecture.md) · [Development status](development.md)

## Reference Target and evaluation inputs

Use one Reference Target backed by Mem0 OSS, Qdrant, SQLite, and Ollama. Start with consecutive HaluMem-Medium history prefixes, then qualify STALE through the same Target. LongMemEval cleaned remains an optional future external comparison or a declared fallback if HaluMem cannot be used. Import MemTraceBench's original Mem0 executions through a separate offline path. Check MemSecBench and MemEvoBench availability and permitted use early, then consider eligible safety and feedback subsets separately after the core workflow. [Benchmark selection and evidence policy](benchmark-evaluation.md)

1. Follow a confirmed native write to an exact historical version, ordered recall, and the actual client request.
2. Assess behavior using a registered independent assertion or a named evaluation method. Keep a rule violation, an incorrect answer, and a suspected cause distinct.
3. Run a control and a candidate Patch from the same verified native baseline. Compare the affected task and a normal task in both conditions.
4. Apply a validated Patch to an independently authorized quiescent demo instance under native preconditions. Capture the actual commit, observe the new result, and recheck the Finding.
5. Run a bounded early investigation against registered defensive relations. Use an authorized Analyst to investigate the same evidence through MCP and continue through the manual workflow when AI is paused.

A semantic fact update can produce a new native ID. Use native CRUD and small control fixtures for exact identity transitions, out-of-order events, replays, missing evidence, access, cancellation, and partial commits. Mark seeded-state interventions as controlled evidence. Select a demonstration from verified development runs and retain every frozen evaluation case, including failures.

Select cases for memory integrity, evolution, utilization, or cumulative behavioral drift. Confirm faults from observed evidence and independent expectations. Measure localization on known faults and detection and repair on a separately frozen pool that retains all outcomes. Track task scores separately from debugger results. [Case classification and evaluation](benchmark-evaluation.md)

## Develop capture alongside the reference workflow

Ship successive slices of the same Mem0 workflow under issue #3. Verify changes that affect the live memory path with deterministic controls and one small relevant replay before expanding it.

| Slice | Acceptance evidence |
| --- | --- |
| Preserve native version times | Use the existing bounded delivery path in the Python SDK and read the authorized creation and modification times at a confirmed Mem0 write. Resolve them from the immutable version, including after a later observation of the same native record. Keep the source session time, backend time, and Journal receipt distinct. |
| Connect the Backend Adapter and Execution Hook | Register the two sources separately with their verified capture capabilities and authorized fields. Bind `RunId` at the trusted task entry and resolve one real recall slot to the actual submitted model context. Verify the task principal against an actual authenticated entry and preserve unknown identity when the basis is missing. Check errors, cancellation, and delivery failure without extra business calls. Use the registered configuration for capability matching. |
| Diagnose continued conversations | Start observing at integration and keep the same native session across successive writes. Verify the extraction input and response at an existing boundary and link any confirmed native writes. Show which evidence is unavailable before inferring why a fact failed to persist. Use independent same-session controls alongside whole-session benchmark replay. |
| Qualify the reference workload | Check HaluMem-Medium availability and permitted use. Replay one consecutive HaluMem prefix and trace the independently relevant fact through native extraction, storage, recall, and actual model context. Qualify STALE as the second format after that slice. Apply the frozen model gates while keeping source session time, native time, independent labels, and Journal time distinct. |

Deterministic SDK compatibility checks compare capture enabled and disabled through LangChain with Qdrant local mode and PydanticAI with SQLite. The reference Target links the actual model request to its recall slot across the registered Backend Adapter and Execution Hook in one isolated replay. The Journal distinguishes observed completion, failure, and cancellation from an unknown task outcome. Task entry evidence has its own acceptance gate. To verify a framework's final model-request boundary, keep the memory backend, model, prepared history, and evaluation fixed. Compare native call counts, arguments, and outcomes with capture enabled and disabled. Verify the final provider payload and native commits at their own boundaries. [Framework compatibility checks](../tests/integration/frameworks/README.md) · [Capture ADR](adr/0001-observe-at-target-boundaries.md)

Use LangChain `create_agent` for the tool-capable Reference Target and expose Bash through a Worker-managed sandbox. Keep the direct replay as a control. First qualify one harmless tool operation on an isolated development replay, with native recall, tool dispatch and outcome, actual next model request, and task output visible. Treat tool access as a distinct Target configuration in evaluation. Continue the native observation and read-only workflows while qualifying this optional configuration. [Reference Agent design](reference-agent.md) · [Benchmark comparison policy](../benchmarks/README.md#compare-target-configurations)

Run Runner restore and isolation trials, Codex access and budget trials, and independent-rule fixtures alongside capture. Move the shared workflow through Journal queries and independent Findings, then through isolated repair, normal regression, and authorized application. Dashboard work follows the first verified data for each step. Use the frozen cases to qualify the resulting workflow.

## Feasibility gates

Run these trials alongside the first HaluMem replay or its declared fallback. Record the exact versions, actual evidence, resource use, and available capability.

| Gate | Minimum real check | If the check fails |
| --- | --- | --- |
| Mem0 and models | Real extraction, embedding dimensions, legal scope filters, cross-session recall, structured output, and native update and delete after a restart. Use frozen development histories for model evaluation. | Try a verified compatible version or configuration and record the affected capability. |
| Capture | Existing operation order, confirmed commits, trusted identity, the actual injection mapping, and exception behavior. | Expose only verified capture and return inconclusive checks for required missing evidence. |
| Codex App Server | Real authentication, MCP, Thread and Turn behavior, session and egress authorization, actual usage, and provider-side spending controls. | Enable a verified authorized mode or keep AI operations disabled. |
| Runner and artifacts | Restore a quiescent native baseline. Prove independent branches and enforce filesystem, network, credential, time, and resource limits. Verify gateway accounting and cleanup. | Keep observation and static checks available while active execution is disabled. |
| Independent evaluation | Exercise tenant_access, current_fact, and determinable task_assertion with positive and negative controls. Verify correct context with an unrelated failure and preservation of normal behavior. | Resolve missing independent facts, rule inputs, and coverage before confirming Findings. |

Of 20 benchmark-derived extractions, at least 19 must satisfy the schema and 18 must preserve independently verified facts and qualifiers. At least 18 of 20 recall tasks must include necessary evidence in the declared top-k. Every legal filter must pass. At least 11 of 12 Target responses must conform to the output contract. Evaluate correctness separately with the appropriate evidence and reference. Start new generation qualification with quantized Qwen 3.5 9B and compare quantized Gemma 4 or GPT-OSS only for a named model limitation. [Model qualification](mem0-feasibility.md#qualify-a-model-change)

## Implementation tasks

The native GitHub relationships track dependencies. The listed gates control which capabilities the build can expose. [MVP specification](https://github.com/CuB3y0nd/memscope/issues/1)

| Task | Blocked by | Acceptance |
| --- | --- | --- |
| [#2 Resolve historical evidence locally](https://github.com/CuB3y0nd/memscope/issues/2) | None | Resolve an exact observed version after a later version exists. Reject unknown and ambiguous references. Distinguish unavailable content from a captured JSON null. |
| [#3 Inspect a real Mem0 write and recall](https://github.com/CuB3y0nd/memscope/issues/3) | #2, Mem0 and capture gates | Register separate Backend Adapter and Execution Hook sources. Qualify the HaluMem primary replay and STALE input through the same Target. Observe native create, update, delete, recall, actual context and task output. Expose capture gaps while preserving original behavior under failures. |
| [#4 Trace the evidence behind a recorded task](https://github.com/CuB3y0nd/memscope/issues/4) | #3 | Serve authorized search, exact inspection, history, Diff, provenance, actual uses, and Run queries. Rebuild the direct relation and use projections. Preserve ordered duplicate slots, identity-only use, uncertain heads, and scoped Coverage. Share Core operations across HTTP and MCP. |
| [#5 Evaluate registered rules against recorded evidence](https://github.com/CuB3y0nd/memscope/issues/5) | #4, evaluation gate | Implement `tenant_access`, `current_fact`, and determinable `task_assertion`. Persist immutable Check Results, Findings and Claims, evidence, and rule versions. Recheck applicability on change and keep independent QA scores and causal hypotheses distinct. |
| [#6 Run a task from a frozen artifact](https://github.com/CuB3y0nd/memscope/issues/6) | #3, Runner gate | Restore verified native artifacts in separate writable branches. Bind production and experiment sources independently. Enforce admission, leases, hard budgets, actual usage, bounded retry, cancellation, and cleanup for the single Runner worker. |
| [#7 Evaluate a native Patch and normal regression](https://github.com/CuB3y0nd/memscope/issues/7) | #5, #6 | Preview and validate native content replacement, removal, and registered retrieval-filter changes using Store-level comparisons. Share one ExperimentSpec across arms, keep fixed revisions, and check affected and normal tasks on fresh branches. |
| [#8 Apply and recheck on the demo instance](https://github.com/CuB3y0nd/memscope/issues/8) | #7 | Enforce independent approval, quiescence, and native preconditions. Handle stale, partial, and unknown outcomes. Record the application and independent recheck. |
| [#9 Investigate with Analyst](https://github.com/CuB3y0nd/memscope/issues/9) | #5, Codex gate | Use a real Codex App Server with authorized MCP, persistent investigations, and interactive and background Turns. Enforce egress, usage, and subscription controls. Verify continued manual investigation during a pause. |
| [#10 Find a risk before the affected task](https://github.com/CuB3y0nd/memscope/issues/10) | #7, #9 | Run committed-change investigations and validate Effective Fact Update, Tenant Isolation, and Persistence Boundary with reachable positive and negative controls. Confirm an early risk before its frozen task. Share the root budget across follow-up work. |
| [#12 Import offline traces for attribution evaluation](https://github.com/CuB3y0nd/memscope/issues/12) | #4 | Preserve original operation references and separate offline provenance for the MemTraceBench Mem0 split. Measure localization against held original labels using equivalent evidence, task, model, and budget. Report faults without acceptable observable causes separately. |
| [#14 Enforce evidence retention, deletion, and recovery](https://github.com/CuB3y0nd/memscope/issues/14) | #4 | Verify content ownership, current authorization, bounded retention, authorized export, erasure without resurrection, and offline backup and recovery. Exercise secondary stores as their capabilities are enabled. |
| [#15 Complete the authenticated Workbench workflows](https://github.com/CuB3y0nd/memscope/issues/15) | #4, plus each flow's service dependencies | Deliver Overview, Memories, Timeline, Findings, Experiments, and Settings with real data, plus the Analyst side panel. Verify onboarding, keyboard operation, scope changes, safe rendering, SSE recovery and Job refresh against real services. |
| [#11 Reproduce and package the verified release](https://github.com/CuB3y0nd/memscope/issues/11) | #4, #14, plus gates for the claimed release level | Reproduce the claimed workflow with locked dependencies and artifacts. Exercise browser and service failures, deterministic safety and performance checks, and the frozen evaluation. |

Issue #3 coordinates smaller slices for [task entry evidence](https://github.com/CuB3y0nd/memscope/issues/18), [capture gaps](https://github.com/CuB3y0nd/memscope/issues/19), [model output qualification](https://github.com/CuB3y0nd/memscope/issues/24), and [ordered recall inspection](https://github.com/CuB3y0nd/memscope/issues/25). Keep the controlled model comparison independent of the first HaluMem observation slice.

The development HTTP API uses /v1 and the observation envelope uses schema version 1. Update service, SDK, browser, and fixtures together. Recreate disposable development databases when initial migrations change.

For the full workbench, use typed TanStack Router resource paths, authorization-scoped TanStack Query state, and a scope-owned event subscription. Export the JSON Schema from the Rust contract and test actual serialization across consumers. The local workbench currently provides direct read-only Journal workflows.

## Operating limits and supported scope

- Use one Runner worker and one Analyst dispatch slot by default. Persist Jobs, leases, attempts, reservations, and usage. Release reserved resources after confirmed stop and cleanup. Interactive and background work need separate authorization and share the available account capacity. Extra Credits default to disabled. Keep strict automatic dispatch paused when the provider cannot enforce the spend boundary.
- Per root investigation, start with at most 12 memories, six tasks or templates, eight existing Findings, provenance depth two, and 64 KiB of content. Allow up to 12 eligible probe candidates, two Analyst Turns, 32 MCP calls, 180 seconds of Analyst runtime, three Patch candidates, and two affected tasks for confirmation. The default background limit is 24 Target generation requests. Configure independent embedding, time, workspace, and concurrency limits. Count follow-ups, failure, retries, and required normal regressions against the same root budget.
- Confirm each comparison arm with at least three independent repetitions, with five as the default maximum. Freeze formal repetitions in advance. A single run per arm is screening. Admit the complete plan, including evaluation and normal regression. Insufficient evidence or a plan that cannot fit the budget stays inconclusive or is rejected.
- Full support covers the pinned Mem0 reference configuration. Further backends, full Audit Mode, arbitrary historical replay, context-only and retrieval-only experiments, general production writes, open-ended fuzzing, OPA, other Analyst providers, distributed scheduling, and advanced UI tooling are deferred. Registered filtering changes still require Store-level verification for this release.

## Delivery milestones

The main implementation path starts with manual diagnosis. From a recorded Run, investigators should be able to follow the original source, native writes or updates, ordered recall, submitted context, and task outcome as far as the evidence permits. When an investigation stops, identify the first missing observation or query capability, independent criterion, or isolated comparison required to proceed. Use replay cases to verify these capabilities in the Workbench and shared Kernel queries. [Evidence queries](architecture.md#journal-and-historical-queries) · [Benchmark evidence policy](benchmark-evaluation.md)

Carry a supported Finding through an isolated native comparison and a fresh independent check after authorized application. Start feasibility work for Runner and Analyst while manual diagnosis proceeds. Coordinate integration with the issue dependencies above.

### Parallel qualification work

| Issue | One independently reviewable slice |
| --- | --- |
| #3 and #24 | Use the completed STALE development pair as a control for scoped capture. Qualify extraction configuration separately on the held HaluMem cohort. |
| #4 and #5 | Start manual investigation with a shared trace from the submitted memory to its recorded source. Prepare independent criteria for cases with a decidable claim and applicable evidence. |
| #6 | Use the controlled native restore path in a bounded task admission trial. Requalify the native state, including any index changed by the approved workload configuration. |
| #9 | Use the packaged offline App Server and Rust client as the control for provider authentication, egress, usage, and spending checks before enabling dispatch. |
| #11 and #12 | Freeze development and formal input groups and independent evaluation criteria before scoring. Verify original MemTraceBench provenance and artifact eligibility as a separate evaluation task. |

Run model-backed checks in sequence on a shared Ollama host. Keep offline input, contract, and browser checks moving while it is occupied. Use a verified baseline to avoid repeated native ingestion when it fits the workload and isolation constraints.

### Slices on the path to release

| Issue | Acceptance for the next slice |
| --- | --- |
| #3 | Verify a scoped extraction observation when the relevant source turn falls outside its capture limit. Preserve the difference between omitted evidence and an omitted native write. Qualify a restored baseline before reusing it. |
| #4 | Follow the verified source of one submitted fragment through the recall slot, immutable version, original write, and extraction event. Expose the same bounded trace in the Workbench and MCP. Identify the first unsupported link and label captured times by their authority. Deliver broader relation traversal, coverage, comparison, and authorization as separate slices. |
| #5 | Persist one independent `current_fact` verdict tied to its observed evidence and applicable time. Cover a confirmed violation, normal memory behavior, a separate task failure, and insufficient evidence. Deliver `tenant_access`, `task_assertion`, and revisioned Finding rechecks as separate slices with their own independent conditions. |
| #6 | Run one real task from a verified native artifact under admission, usage measurement, cancellation, and cleanup controls. Verify separate experimental arms and durable recovery in the following slice. |
| #7 | Compare one supported native edit with a matched control and a normal task. Confirm with independent repetitions under the operating limits. Qualify a safety candidate and each remaining promised native edit in separate comparisons. |
| #8 | Apply one independently approved repair to a quiescent demo instance. Record the native commit and run a fresh independent recheck. Verify stale, revoked, partial, and uncertain applications separately. |
| #9 and #10 | Finish one bounded interactive investigation with authorized evidence citations. Then verify durable background execution and accounting. Verify that one registered risk check produces a confirmed Finding before the held task. Qualify each remaining registered relation with positive and negative controls. |
| #14 and #15 | Verify evidence erasure, revocation, and restore without resurrection. Deliver each of the six Workbench flows against its verified API, with authorization, reconnect, and failure-path checks for that flow. |
| #11 | Qualify clean installation, frozen evaluation, non-interference, and scale separately. Package the build after the applicable safety gates, reliability and safety repairs, early finding, and normal-task regressions pass. |

## Evaluation and release

- Freeze separate Fault Localization and Detection & Repair sets. Before formal runs, fix source overlap groups, task inputs, strata and seed, independent evaluation, repetitions, time windows, release configuration, and budgets. Record planned, eligible, attempted, completed, assessable, and missing cases. Report questions, independent histories, runs, and unique faults separately. [Evaluation sets and denominators](benchmark-evaluation.md#freeze-and-evaluate-two-sets)
- Use at least six HaluMem-Medium smoke tasks within or alongside at least 12 development tasks. Freeze at least six formal prefixes from distinct original users outside the development users. For STALE, use at least one development scenario and one independent formal scenario, with at least two preselected probes each. Report any shortfall in permitted data or execution resources. A future LongMemEval fallback requires separate qualification and reported coverage.
- Cover native CRUD, scoped access, persistence, non-memory failures, and normal regression with controlled tests. Verify one native reliability repair and one native safety repair with normal-task regressions. Verify at least one independently confirmed early finding for the complete MVP.
- Target at least 12 deduplicated, independently evaluable cases from the MemTraceBench Mem0 split, grouped by original history, with known faults and available independently confirmed non-memory controls. Record trace skips, mapping failures, unlocalizable faults, missed findings, and unavailable conditions. Report unavailable MemSecBench safety and MemEvoBench feedback coverage separately. Deterministic safety and an independently confirmed early finding remain release requirements for the complete MVP.
- Compare native evidence with Kernel investigation under equivalent conditions. Compare static, current-state, and counterfactual checks. Compare the baseline Target, capture alone, capture with analysis, and capture with isolated experiments. Record native effects, P50/P95/P99, resources, errors, and queue drops and backlog. The SDK P95 overhead target is the greater of 5% or 5 ms, with model latency measured separately.
- Use 1,000 events for smoke and 10,000 and 100,000 for scale tests. Cover relation fan-in and fan-out, late links, low authorization hit rate, retention and rebuild. Measure storage and WAL, index/query latency, projection and visibility lag, and recovery from a burst. Record the test conditions and actual measurements against the targets of 100,000 historical versions, a 1,000 events/s peak, and P95 event visibility under one second. For the Workbench, measure P95 first data within one second in Memories and Findings and common local queries within 300 ms.
- Verify authorization and content isolation, immutable references, deletion and restore, conflict and unknown-commit handling, and cleanup for each exposed capability. A change is ready when the real workflow, failure recovery, permissions and Coverage, stored evidence, shared fixtures, automated checks, and reproduction instructions agree.

| Evidence available | Release level |
| --- | --- |
| Real observation, historical lookup, and read-only safeguards | Pure Observer preview |
| The observer gates, independent checks, and isolated manual verification | Human-driven Debugger preview |
| All product capabilities assigned in the implementation table and their deterministic safeguards, including authorized demo repair, bounded early detection, verified Analyst, and the full Workbench | Complete MVP |
| A failed safeguard cannot be isolated from the available capabilities | Hold the build |

Choose a verified real development run for the walkthrough. Give reviewers a permitted source selector, the tested build and configuration, and the independent evaluation method. Keep private run identifiers with their evidence.

External evidence access is an evaluation dependency. If MemTraceBench or a safety dataset cannot be evaluated within its terms and evidence requirements, record the missing comparison and limit the research claim. Keep the deterministic product gates and the independently checked native repair cases.

For a scope change, record the feasibility, correctness, safety, or workflow evidence that justifies it. Update the architecture, affected issue criteria, verification evidence, and release level together. Record interface or data migration impact and any work displaced by the change. At release, report which gates passed and which capabilities the build actually enables.

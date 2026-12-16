# MVP roadmap

On the experimental branch, follow the [repair-first sequence and exit criteria](memory-debugging.md#scope-and-sequence). The release criteria below track the frozen comparison on `master`. Experimental results do not close its rule or release requirements.

The [verification study](experiments/verification.md) repeated one complete recovery. A second independent recovery is still required. Preserve the original native checkpoint, freeze a useful normal task before seeing answers and verify it on the unchanged copy. Retain failures. Keep unattended discovery and total cost reduction open until the monitor catches independently confirmed harmful changes on separate histories and the comparison accounts for acquiring citations.

MemScope investigates memory faults in long-running agents. The MVP follows a real memory observation through an independent check, an isolated native repair comparison, and an authorized demo application with a fresh recheck. The only fully supported Target profile is Mem0 OSS with Qdrant, SQLite, and llama.cpp. [Architecture](architecture.md) · [Verified development status](development.md) · [MVP tracker](https://github.com/CuB3y0nd/memscope/issues/1)

## Release criteria

| Capability | Required evidence |
| --- | --- |
| Benchmark Agent | One OpenAI Agents SDK application for original HaluMem and STALE histories and finite real feedback. Qualify native writes and physical state, actual historical reference time, and enabled model capabilities. Qualify the separate Sandbox before enabling Bash. |
| SDK and Journal | One-call component instrumentation and a Task Scope around real task entry. Verify actual commits, recalled slots, individual model requests, explainable business time, terminal outcomes, immutable references, permissions, idempotence, and late evidence. |
| MemSpec | Compile standalone MSL files against fixed event views and seven primitives. Verify separately approved bindings, independent text inputs, historical read permissions, bounded three-valued evaluation, reproducible evidence, conformance and incremental/full equivalence. |
| Independent evaluation | Preregistered authorized slots, versioned criteria, hidden-label isolation, normal and non-memory controls, and explicit unknowns for the four memory fault families. |
| Finding and Analyst | Rule-first discovery and one independently supported early risk before the preregistered affected task. Verify 13 authorized tools and actual Codex App Server with bounded privileges, time and metering. Keep manual investigation functional. |
| Runner and Patch | Restore independent native clones from one complete cold baseline. Run the approved existing application through its normal entry point. Verify task correlation, business time, tool configuration, native edits, safety controls, normal regression, and independently authorized quiescent demo apply and fresh recheck. |
| Workbench | Find a real Finding and its published comparison from the inbox. Read the rule, recorded outcomes and specific gaps, and follow the original evidence. Browse recorded activity and search memory before a Finding exists. In Rules, verify source diagnostics, drafts, binding review, approval, checks from actual recordings, single-subject reference approval, and coverage. Verify SDK connection at application startup and show it separately from captured evidence and runtime state. Exercise update, revocation, recovery and permission changes in a real browser. |
| Release | Reproduce claimed capabilities from a clean host. Publish frozen evaluation, security, isolation, non-interference and performance results, including omissions. |

An **Observer** release requires verified observation and independent checks.
A **Human-driven Debugger** release additionally requires verified Runner and
human-led repair. Claim **Complete MVP** after all core engineering and safety
gates pass. Demonstrate the full native repair loop on one qualified natural
development fault. Report actual outcomes across the four fault families.
Unsupported mechanisms, unreproduced faults and insufficient evidence remain
visible.

## Sequence

| Stage | Parallel work and exit gate |
| --- | --- |
| First 2–3 days | Qualify Mem0 models, embeddings, CRUD, actual time handling and tool compatibility. In parallel, verify SDK attach/task/provenance and non-interference, Codex authentication and limits, the ordinary application entry in a cold restore, and one independently approved input and historical permission query. Check MemEvoBench rights and protocol now. Record a scope reduction if a prerequisite fails. |
| Week 1 | Freeze the shared wire contract and build typed capture and the single-file MemSpec compiler with source diagnostics, a fixed binding, an explicit input and historical read permission in parallel. Run a real HaluMem task through the Python Target, verify business time, and run one independent check without Analyst. Prepare evaluation inputs separately. Build the Workbench shell, including Overview and Setup, against the actual contracts. |
| Week 2 | Connect real Findings, CheckResults, the evidence Inspector and its bounded read-only graph, Setup connection status and actual binding details pinned to the checked revision. Verify HaluMem/STALE rule templates, semantic evaluation, state snapshots, and at least one runnable native repair comparison. Start bounded feedback through the normal application entry and freeze formal cohorts. |
| Week 3 | Integrate Codex Analyst and real Workbench verification. Complete native experiments, normal and safety regression, bounded feedback results, version diff, independent approval, controlled demo apply and fresh recheck. In Rules, complete draft review, mode approval, the Run check workflow, explicit reference approval and coverage. Demonstrate an independently checked early risk. |
| Week 4 | Run the frozen four-family evaluation, original MemTraceBench localization, security and performance tests, browser and clean-host checks, and focused LangChain and LangGraph compatibility tests. Test Harness attachment and native Store identity independently. Publish actual denominators. |

The critical path is typed real evidence → approved MSL rule and independent evidence → observed fault → isolated native counterfactual and independent checks → approved demo apply and fresh recheck. Start cold restore, Codex authentication and bounded feedback feasibility in parallel. The formal suite starts once typed evidence and executable MemSpec are available. If a qualifying natural fault or native baseline is still unavailable at the end of Week 2, use the strongest verified lower release path and keep the unresolved gates visible.

## Four-family evaluation

Develop memory integrity, evolution, utilization, and cumulative feedback
cases in parallel as their inputs and evidence become available. Use each
replay to qualify the independent check and the evidence query it needs.
Claim root-cause ability for a family only after faults are independently
confirmed and correctly localized in at least two independent histories or
feedback trajectories. Aim to verify one native repair per family as a
research target. Qualify the complete MVP and its authorized demo against the
release criteria. [Benchmark evidence policy](benchmark-evaluation.md)

## Workstream entry points

[Freeze the typed observation contract](https://github.com/CuB3y0nd/memscope/issues/41) before production producers and shared queries bind to it. Prepare [rule bindings, independent inputs and historical read permissions](https://github.com/CuB3y0nd/memscope/issues/42), native restore, runtime and dataset feasibility in parallel. Once the observation and compiler contracts settle, connect [independent evaluation](https://github.com/CuB3y0nd/memscope/issues/43) and verify [finite feedback](https://github.com/CuB3y0nd/memscope/issues/44) through the same Target and Runner.

The issue dependencies govern acceptance of integrated behavior. The [Workbench shell](https://github.com/CuB3y0nd/memscope/issues/15) and the cold restore, Codex authentication, and feedback feasibility checks can start from their existing contracts while their integration dependencies are open. Use the [release checklist](https://github.com/CuB3y0nd/memscope/issues/11) to freeze evidence and determine the actual release level.

## Rule delivery and acceptance

- [Static analysis and evaluation](https://github.com/CuB3y0nd/memscope/issues/5) share one Rust implementation. Verify syntax, types, stable diagnostics, formatting, lint, offline fixtures, explanations and bounded evidence resolution independently. Compilation gives no assurance of runtime evidence or permission.
- [Binding approval](https://github.com/CuB3y0nd/memscope/issues/42) freezes a declaration, source, scope, selector, basis, strength, severity and evaluation mode. Selected is the default. Continuous admits matching commits after activation. Preserve prior revisions, outstanding work and gaps. Parameterized Continuous approval requires a qualified future independent input supply path. Both modes enforce mandatory experiment slots and safety checks.
- [Independent evaluation](https://github.com/CuB3y0nd/memscope/issues/43) freezes input data before execution. Bind it to real subjects after observation. Select subjects independently of label availability. Distinguish a missing input, a proven empty collection, inadequate coverage and a verified violation. Apply fixed entailment to explicit per-fact obligations and reserve criteria for independent task behavior and effective state. Treat structured client requests as a gap for full-text checks unless the complete text boundary is qualified.
- One local Workbench sign-in covers public rule management and check submission through Core. The Rules page uses the same compiler as the CLI. Verify historical revision links, stale diagnostics, source conflicts, and data removal on revocation. Use a shared sheet for actual subjects and validate once-per-request approval, applicability, missing versus explicit empty reference, unauthorized submission, and recovery. Keep CodeMirror on demand and exercise the same-origin plain text path as well. Language Server Protocol support is outside the MVP. [Workbench acceptance](https://github.com/CuB3y0nd/memscope/issues/15) · [Rule management acceptance](https://github.com/CuB3y0nd/memscope/issues/42)

## Boundaries

- Keep production observation passive and use the Journal for debugging reads. Qualify native capabilities before enabling them. Surface coverage gaps and conflicting claims.
- Start with a tool-free Target. Enable one Bash tool only after verifying separate isolation and resource controls. Keep application launch and task transport in the approved baseline artifact.
- Evaluate native ReplaceContent and Remove. Enable Create for proven omission and qualified infer=False behavior. Admit required safety and normal controls, use independent clones, and keep native state verification separate from task behavior.
- Bound investigations by identity, evidence, spend and cleanup. Defaults are 12 candidate memories, six tasks, eight Findings, provenance depth two and 64 KiB of content. Permit up to two Analyst turns, 32 tool calls, 180 seconds, three patch candidates, two failure confirmations and 24 total Target generations including retries, extraction and regressions. Set independent embedding, workspace, time and concurrency limits. One Analyst and one Runner worker are the defaults. An independently approved preregistered offline plan can use its own hard limits.
- Keep general production mutation, virtual overlays, filter/config patches, partial context or retrieval interventions, generic fuzzing, generated workloads, universal snapshotting, strong audit modes and distributed execution outside this release.
- Use the [benchmark evidence policy](benchmark-evaluation.md) to select and freeze cohorts. A public source locator plus an input and configuration recipe makes a result independently checkable. Keep source datasets and generated artifacts out of version control.

The [MVP tracker](https://github.com/CuB3y0nd/memscope/issues/1) owns the live issue dependency graph and acceptance state.

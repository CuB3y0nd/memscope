# MVP roadmap

MemScope investigates memory faults in long-running agents. The MVP follows a real memory observation through an independent check, an isolated native repair comparison, and an authorized demo application with a fresh recheck. The only fully supported Target profile is Mem0 OSS with Qdrant, SQLite, and Ollama. [Architecture](architecture.md) · [Verified development status](development.md) · [MVP tracker](https://github.com/CuB3y0nd/memscope/issues/1)

## Release criteria

| Capability | Required evidence |
| --- | --- |
| Reference Target | Original HaluMem history, a STALE loader, and bounded real feedback through the same registered Target entry. Qualify each enabled native capability. |
| SDK and Journal | Passive capture of real commits, recall, submitted context and terminal outcomes. Verify immutable references, producer coverage, permissions, idempotence, and late evidence. |
| MemSpec | Typed language with approved modules and bindings, independent facts, eleven primitives, bounded evaluation, repeatable tooling, conformance and incremental/full-result equivalence. |
| Independent evaluation | Preregistered authorized slots, versioned criteria, hidden-label isolation, normal and non-memory controls, and explicit unknowns for the four memory fault families. |
| Finding and Analyst | Rule-first discovery and one independently supported early risk before the preregistered affected task. Verify 13 authorized tools and actual Codex App Server with bounded privileges, time and metering. Keep manual investigation functional. |
| Runner and Patch | Restore independent native clones from one complete cold basis. Verify registered workloads and native edits, safety controls, normal regression, and independently authorized quiescent demo apply and fresh recheck. |
| Workspace and Setup | Follow a real Finding through Overview, Evidence, and Verification. Provide direct scoped evidence lookup, and verify browser update, revocation, recovery and approval behavior. |
| Release | Reproduce claimed capabilities from a clean host. Publish frozen evaluation, security, isolation, non-interference and performance results, including omissions. |

An **Observer** release requires verified observation and independent checks. A **Human-driven Debugger** release additionally requires verified Runner and human-led repair. Claim **Complete MVP** after all core engineering and safety gates pass. Report the actual outcome for each representative memory fault family. Unsupported mechanisms, unreproduced faults and insufficient evidence remain visible.

## Sequence

| Stage | Parallel work and exit gate |
| --- | --- |
| First 2–3 days | Qualify the actual Mem0 model, embedding and CRUD profile, passive capture, Codex authentication/egress/metering, cold Runner restoration and feedback, and independent facts and evaluation. Check MemEvoBench rights and protocol now. Record a scope reduction if a prerequisite fails. |
| Week 1 | Freeze the shared wire contract, then develop typed observation and the smallest executable MemSpec path in parallel. Capture a real HaluMem smoke task and run an independent fact check without Analyst. Prepare benchmark rights, fixtures and separated evaluator inputs. |
| Week 2 | Connect real Findings, evidence queries, HaluMem/STALE rule templates, semantic evaluation and state snapshots. Verify a first native comparison, start bounded feedback through the same Target entry, and freeze formal cohorts. A Workspace shell can use verified API fixtures while service gates run. |
| Week 3 | Integrate Codex Analyst and Workspace once authorized queries and CheckResult settle. Complete native experiments, normal and safety regression, bounded feedback, controlled demo apply and fresh recheck. Demonstrate an independently checked early risk. |
| Week 4 | Run the frozen four-family evaluation, original MemTraceBench localizations, security and performance tests, browser workflows and clean-host deployment. Repair scoped gaps and publish the actual denominator. |

The critical path is typed real evidence → MemSpec and independent facts → observed fault → isolated native counterfactual and independent checks → approved demo apply and fresh recheck. Start laboratory and runtime feasibility in parallel. The formal suite starts once typed evidence and executable MemSpec are available.

## Workstream entry points

[Freeze the typed observation contract](https://github.com/CuB3y0nd/memscope/issues/41) before production producers and shared queries bind to it. Prepare [approved modules and facts](https://github.com/CuB3y0nd/memscope/issues/42), native restore, runtime and dataset feasibility in parallel. Once the observation and compiler contracts settle, connect [independent evaluation](https://github.com/CuB3y0nd/memscope/issues/43) and verify [finite feedback](https://github.com/CuB3y0nd/memscope/issues/44) through the same Target and Runner. Use the [release checklist](https://github.com/CuB3y0nd/memscope/issues/11) to freeze evidence and determine the actual release level.

## Boundaries

- Keep production observation passive and use the Journal for debugging reads. Qualify native capabilities before enabling them. Surface coverage gaps and conflicting claims.
- Evaluate native ReplaceContent and Remove. Enable Create for proven omission and qualified infer=False behavior. Admit required safety and normal controls, use independent clones, and keep native state verification separate from task behavior.
- Bound investigations by identity, evidence, spend and cleanup. Defaults are 12 candidate memories, six tasks, eight Findings, provenance depth two and 64 KiB of content. Permit up to two Analyst turns, 32 tool calls, 180 seconds, three patch candidates, two failure confirmations and 24 total Target generations including retries, extraction and regressions. Set independent embedding, workspace, time and concurrency limits. One Analyst and one Runner worker are the defaults. An independently approved preregistered offline plan can use its own hard limits.
- Keep general production mutation, virtual overlays, filter/config patches, partial context or retrieval interventions, generic fuzzing, generated workloads, universal snapshotting, strong audit modes and distributed execution outside this release.
- Use the [benchmark evidence policy](benchmark-evaluation.md) to select and freeze cohorts. A public source locator plus an input and configuration recipe makes a result independently checkable. Keep source datasets and generated artifacts out of version control.

The [MVP tracker](https://github.com/CuB3y0nd/memscope/issues/1) owns the live issue dependency graph and acceptance state.

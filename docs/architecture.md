# MemScope architecture

MemScope is a memory debugger for long-running AI agents. It investigates whether memory evolves correctly and whether an agent uses it correctly across tasks. The same evidence workflow addresses compromised memory integrity, incorrect updates or forgetting, incorrect retrieval or use, and behavioral drift that accumulates across tasks.

This document describes the MVP design. The local preview captures and reads a limited set of Journal evidence from benchmark workloads on one Mem0 integration. Check its supported fields and measured capabilities before extending the protocol. [Current Journal contract](journal-contract.md) · [Development status](development.md) · [Glossary](../GLOSSARY.md)

## System boundaries

Three sources carry different kinds of authority.

| Source | Authoritative for |
| --- | --- |
| Target | Live native memory, retrieval, and business state |
| Memory Journal | The evidence MemScope captured, within its recorded coverage |
| Memory Specification | Independently approved business facts and rules, with their effective versions |

The Target's native agent and memory work together. The diagram shows how MemScope observes production and isolated task evidence and how it controls experiments and authorized demo repair.

```mermaid
flowchart TD
    Target[Production Target] -. Native operation and task evidence .-> ProdSDK[Production SDK source]
    ProdSDK -->|Memory IR| Core[MemScope Core]
    Core --- Journal[(PostgreSQL Journal and Core records)]
    Specification[Independent Memory Specification] --> Core
    Dashboard[Dashboard] -->|HTTP| Core
    Core -->|SSE notifications| Dashboard
    Analyst[Restricted Analyst] -->|MCP| Core
    Baseline[Approved read-only baseline] --> Runner[Isolated Runner]
    Core -->|Admitted plan and budget| Runner
    Runner -->|Completion, evidence boundaries, and usage| Core
    Runner --> Sandbox[Independent Target copy]
    Sandbox -. Per-execution evidence .-> ExperimentSDK[Experiment SDK source]
    ExperimentSDK -->|Memory IR| Core
    Core -->|Independently authorized plan| Apply[Registered demo repair entry point]
    Apply -->|Native edit| Demo[Quiescent demo Target]
    Demo -. Fresh evidence .-> DemoSDK[Demo SDK source]
    DemoSDK -->|Memory IR| Core
```

The Target's agent continues to use its own memory and tools. The Backend Adapter captures native operations, and Execution Hooks capture the task evidence needed to understand them. Both use the Memory Intermediate Representation (Memory IR). Production and each isolated execution use separately registered sources and credentials, even though they share an event format. The Runner reports process completion, capture boundaries, and resource usage over a separate control path. The repair entry point belongs to the authorized demo instance and performs any native edit within that instance.

| Implementation role | Design responsibility |
| --- | --- |
| `memscope-protocol` | Shared, versioned serialization types and reference contracts |
| `memscope-core` | Ingestion, Journal and indexes, Kernel operations, authorization, independent evaluation, scheduling, and budget enforcement |
| `memscope-server` | Process configuration and HTTP, Server-Sent Events (SSE), and Model Context Protocol (MCP) transport |
| Python SDK and Reference Target | Native adapter and task hooks, with example-specific policies and fixtures owned by the Reference Target and its specification provider |
| Python Runner and Codex Analyst | Separate restricted runtimes for actual Target execution and evidence-based assistance, respectively |
| Dashboard | Browser access to Core evidence, investigation, and authorized administration |

The Rust server assembles protocol and Core modules into one application. PostgreSQL is its persistent service dependency. The Reference Target's Mem0 OSS, Qdrant, SQLite history, and local model dependencies belong to the Target deployment. The Runner requires a dedicated Worker when experiments are enabled. The Analyst uses a dedicated Codex App Server runtime when AI assistance is enabled. The Observer workflow consists of evidence capture and inspection and can run independently of these two runtimes.

## Capture evidence during existing Target operations

In Observability Mode, an Adapter preserves native call counts, arguments, results, exceptions, cancellation, and behavior-related state changes. At the existing operation boundary, the SDK copies allowed fields into a bounded immutable snapshot and tries to enqueue it without waiting. The queue has limits on event count and bytes. Capture failures and overload leave the business call intact and report gaps where possible. Measure CPU, memory, latency, and throughput separately from checks of native behavior.

Backend Adapters capture the actual request, response, failure, and confirmed change when the integration exposes those boundaries. Execution Hooks capture the authenticated business principal, effective configuration, real retrieval references and context fragments, and the structured business outcome. Keep each of these observations scoped to what the source could see. For example, a client-visible model request establishes what reached that client boundary. Server receipt and business effects require their own evidence.

Treat a request, a return, and a confirmed native commit as separate observations. For an asynchronous operation, capture commit evidence at its actual boundary. If a call fails after one native change committed, retain the failed call and the independently confirmed change. Record unknown effects as gaps. Kernel queries read the Journal and its indexes, so a diagnostic lookup cannot cause retrieval feedback such as access updates, reinforcement, or decay. [ADR 0001](adr/0001-observe-at-target-boundaries.md)

### Reference Target and benchmark workloads

The Reference Target is a multi-session question-answering application backed by Mem0 OSS, Qdrant, SQLite, and Ollama. LongMemEval is the primary development workload. LoCoMo uses the same executable through a second loader. Each replay runs the allowed history prefix through native extraction, searches from a new session, and sends the selected native recall into the actual model request. The Journal records what happened. [Run a benchmark case](../examples/conversation-agent/README.md)

The loaders preserve the original input, speaker identities, recorded times, and source locations on the trusted side. The execution container receives one prepared input with opaque identifiers. Raw datasets, mapping records, and evaluation labels stay on the trusted side. Benchmark metadata belongs to workload provenance, outside production Memory IR. MemTraceBench uses a separate offline import path for recorded executions and their original labels. [Benchmark inputs](../benchmarks/README.md) · [ADR 0005](adr/0005-keep-target-rules-out-of-core.md)

A semantic change in a history may create a new native ID. Verify exact same-ID update and delete semantics with controlled native operations. Verify retries, scope, ordering, and unavailable content with minimal deterministic tests. Before restoring a baseline, check the actual Qdrant, SQLite, task, and runtime configuration at a consistent quiescent cut. Reuse a frozen native baseline only when its actual identity and approved inputs match. Restore fresh writable state for each task, arm, repetition, and attempt.

## Journal and historical queries

Memory IR uses one event envelope for memory evidence and memory-related execution evidence. A source scopes a native identity, a producer and epoch scope the sender sequence, and a `RunId` links the evidence of an actual task across registered sources. Core binds registrations and execution scope from authenticated credentials. A Target business principal and a MemScope caller have separate authorization domains. A `MemoryKey` identifies a native record within its source and lifecycle. A `MemoryRef` fixes an observed version of that identity. Run and content references carry their own authorization checks.

The Journal records native operations, state observations, confirmed mutations, actual retrieval, task boundaries, and context use. Each retrieval item keeps its original position and any reliably known identity and version. A context fragment can point to verified version references or exact retrieval slots. If an item is observed and its version remains unknown, preserve that uncertainty alongside the captured content. Explicit mappings connect versions, inputs, retrieval items, and injected fragments. Shared text, a shared run, and a version transition alone give no evidence of information derivation.

| Boundary | Invariant |
| --- | --- |
| Ingestion | Freeze stable event and local reference IDs before retry. In one transaction bind sources and runs, check deduplication, append original evidence, and record content ownership and state evidence. A reused ID with changed content is a conflict. An acknowledgment proves only that the Journal committed. |
| History | Append immutable observed versions. Resolve local references to formal ones after validating scope, type, and the actual referenced slot. Keep late references pending and resolve them against actual evidence as it arrives. |
| Current projection | A trusted native order or a verified baseline can establish the latest known state. Late older events extend history. Unresolved conflicts or gaps limit the head's validity. A deletion requires confirmed absence at the relevant native boundary. |
| Derived indexes | Project direct evidence links and observed uses with a bounded durable consumer. Commit the derived updates and checkpoint together. A checkpoint measures work completed by that consumer. |
| Queries | Use explicit version or event references, bounded pages and traversal, a fixed Journal knowledge boundary, and stated projection progress. Recheck current authorization and availability for each returned object. |

Store original events, immutable versions, content objects, and reconstructible indexes in PostgreSQL. A short transaction serializes per-project Journal positions. Those positions order committed Journal evidence. Native occurrence and business effective time use independent evidence. For instance, a task might recall `v3`, a later native operation might commit `v4`, and the context event from the first task might arrive last. The context still points to `v3`, while the current projection can advance to `v4`. [ADR 0002](adr/0002-store-immutable-observed-history.md)

The local preview implements an append-only subset of this design. It binds one source to one Journal database and uses separate ingest and read credentials. The Journal assigns a formal version ID when it records a confirmed write and retains its link to the original capture event. With the current capture boundaries, the Journal can verify historical versions and context use. A verified current state requires trusted native ordering or a verified baseline from the Target. [Current Journal contract](journal-contract.md)

Coverage is scoped to a source, range, run, evidence kind, or field. `Complete` requires a verified capture contract for that scope. `Pending` means evidence might still arrive, `Partial` means the scope has known gaps, `Unknown` means completeness cannot be determined, and `Unavailable` means evidence cannot be obtained. A continuous sender sequence cannot detect events lost before transmission at the end of a production stream. An empty result always needs its query scope and coverage. Capture state such as redaction or truncation describes what the source saved. Read-time availability also depends on authorization and retention.

## Diagnose with independent evidence

The Kernel supplies memory search, version inspection and diff, bounded source tracing, observed uses, and a run view of the actual task, configuration, retrieval, injection, result, and coverage. Developers and the Analyst use the same Core operations. Every historical detail opens at the recorded version or event. The Dashboard exposes separate collection, projection, and investigation progress. SSE notifies clients of committed updates. After reconnecting, clients query the durable resources again. [ADR 0004](adr/0004-share-core-across-transports.md)

An independent check resolves its observed inputs and the applicable versioned Specification before evaluating. Registered checkers declare their subject types, input schemas, and coverage requirements. `tenant_access` checks independent permissions at retrieval, context exposure, or observed disclosure. `current_fact` needs an independently identified entity, state key, and effective fact. `task_assertion` evaluates a determinable assertion against the recorded result. Missing required facts or coverage yield `Inconclusive`. A confirmed violation at one stage remains valid evidence for that stage even if later stages are unknown.

Core owns authorization, frozen evidence resolution, checker invocation, and durable results. Natural-language QA is evaluated independently with a recorded method, version, and uncertainty. Benchmark answer labels describe task evaluation. A claim about a faulty memory operation requires additional evidence. [ADR 0005](adr/0005-keep-target-rules-out-of-core.md)

A `CheckResult` fixes the inputs, applicable time, rule and fact versions, knowledge boundary, and coverage used in the evaluation. A Finding holds separately assessed claims. Historical text, its recorded injection, an incorrect answer, and a hypothesized cause each need their own evidence. A controlled comparison can test the suspected effect. A later version, rule change, or new evidence can change current applicability. A new check or Finding revision records that change and retains the original result within its retention policy.

## Validate and apply a repair

Use static evidence when it answers the investigation. A behavioral claim can require an experiment. A `Candidate Patch` is an immutable plan tied to a Finding revision and specific expected native state. For the MVP, the planned native edit capabilities are content replacement, removal, and changes to a registered retrieval filter. Each edit requires tested preconditions, an approved scope, and verifiable native effects on the pinned backend.

Core admits an `ExperimentSpec` with an approved immutable baseline, registered tasks, interventions, independent evaluation, and a full resource reservation. Each arm, repetition, and retry starts with its own copy, session state, caches, data, and source credentials. The Runner establishes process, filesystem, network, and resource restrictions before loading registered code. The Runner verifies the baseline's manifest and keeps it read-only. The control and treatment arms use the real task entry point and equivalent starting conditions. A store-level experiment applies the native edit in the treatment arm and runs normal retrieval again. It also checks independent normal-task regressions under control and treatment conditions.

Freeze each experiment evaluation's execution set and evidence boundaries. The Runner supplies completion and capture boundaries by source, and Core uses the committed Journal records to decide whether the required coverage arrived. A stopped or incomplete execution can still contain useful observed evidence. Later evidence can support a separate evaluation revision. Evaluate the measured effect under its task, baseline, rules, and configuration. For stochastic behavior, compare independent repetitions and report uncertainty and failures. Claims about unique historical causation require further evidence.

Apply a validated Patch only on a separately authorized, quiescent demo instance. Quiescence covers every writer that can affect the validation, including retrieval feedback, background work, and configuration changes. Verify the native identity, expected state, validation dependencies, and scope of approval at the registered execution entry point. Apply the fixed edit plan and retain the actual native receipt and observation separately. A partial or unknown commit stops further writes in the affected scope until authorized reconciliation. Close the current Finding only after fresh observed evidence and an independent check confirm the desired result. [ADR 0003](adr/0003-isolate-experiments-and-authorize-native-repair.md)

## Investigation scheduling and operational safeguards

Core begins with committed evidence and deterministic checks. It then uses bounded local queries and previously evaluated results to decide whether it needs Analyst assistance or an isolated run. The design enables only registered defensive checks and tasks in approved isolated environments. Experimental evidence feeds its own investigation. Committed production evidence and explicit recheck triggers drive current-state evaluation. Durable Jobs, leases, attempts, limits, and deduplication keep these paths restartable and bounded.

The Analyst can read authorized evidence and submit hypotheses and proposals through Core. An Analyst's text carries the authority of a proposal. Treat captured memory, user text, and tool output as untrusted data. Core approves tools and operations independently of the content, and verifies model egress separately from read access. Keep background investigations in isolated Threads, preserve structured investigation state in Core, and protect interactive budget. Admit experiments only if funds and capacity cover the complete comparison and its normal regressions. Count failed provider requests and retries in the actual usage where the provider reports it. Release resources only when the execution and cleanup are confirmed. Enable automated Analyst dispatch only when the configured authorization, isolation, and provider spending controls are verified.

Use scoped ingest-only credentials, independently authorized management operations, and localhost exposure by default. Apply capture minimization before data leaves the Target. Keep storage references separate from lineage. Content may be deduplicated within a compatible authorization and retention domain, while access still requires the authorized parent object and reference slot. A native business deletion can retain its authorized history. An authorized MemScope deletion blocks access and re-ingestion before cleaning affected evidence, derived state, and stored execution copies, including any Analyst artifacts. Recover from backups in isolation and reapply current deletion and authorization policy before enabling access.

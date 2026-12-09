# MemScope architecture

MemScope is a memory debugger for long-running AI agents. It investigates whether memory evolves correctly and whether an agent uses it correctly across tasks. The same evidence workflow addresses compromised memory integrity, incorrect updates or forgetting, incorrect retrieval or use, and behavioral drift that accumulates across tasks.

This document describes the full MVP design for developers building or evaluating MemScope. The local preview captures and reads a limited set of Journal evidence from benchmark workloads on one Mem0 integration. Use the Journal contract for implemented behavior, development status for measured capability, and the roadmap for delivery and release gates. [Current Journal contract](journal-contract.md) · [Development status](development.md) · [Roadmap](roadmap.md) · [Glossary](../GLOSSARY.md)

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

Model and provider choices belong to the Target's recorded execution configuration. Map each supported client's actual request and outcome boundaries into the shared evidence contract. Core resolves writes, recall slots, and context origins from their recorded references. Evaluate behavioral effects under the model configuration that actually ran. When an extraction or embedding change alters native state or retrieval, qualify the new configuration and prepare a matching baseline. [Local evidence and model comparison](mem0-feasibility.md#compare-answer-models-on-the-same-evidence)

| Implementation role | Design responsibility |
| --- | --- |
| `memscope-protocol` | Shared, versioned serialization types and reference contracts |
| `memscope-core` | Ingestion, Journal and indexes, Kernel operations, authorization, independent evaluation, scheduling, and budget enforcement |
| `memscope-server` | The `memscope` executable, process configuration, and HTTP, Server-Sent Events (SSE), and Model Context Protocol (MCP) transport |
| Python SDK and Reference Target | Native adapter and task hooks, with example-specific policies and fixtures owned by the Reference Target and its specification provider |
| Python Runner and Codex Analyst | Separate restricted runtimes for actual Target execution and evidence-based assistance, respectively |
| Dashboard | Browser access to Core evidence, investigation, and authorized administration |

### Deployment

The Rust server assembles Core and the HTTP, SSE, and MCP transports into one application. PostgreSQL is its only persistent service dependency and stores the Journal, diagnostic records, Jobs, and resource ledger. The server serves the static Dashboard build. The browser connects to the server through the same origin. The Reference Target's Mem0 OSS, Qdrant, SQLite history, and Ollama dependencies belong to the Target deployment. The full MVP uses a separately provisioned Worker for the Runner and a restricted Codex App Server container for the Analyst.

| Workflow | Required capabilities |
| --- | --- |
| Pure Observer | Core, PostgreSQL, Dashboard, and registered capture sources provide evidence inspection. |
| Human-driven Debugging | The same workspace adds independent checks and a verified Runner for isolated diagnosis and repair validation. |
| AI-assisted Debugging | The same investigation adds the Analyst after its identity, knowledge scope, network policy, and spending controls pass verification. |

Each workflow uses the same persisted records and Core authorization. The service defaults to local exposure. Remote deployment requires verified HTTPS and authentication. [Security policy](../SECURITY.md)

## Capture evidence during existing Target operations

Start Observability Mode when the operator registers and instruments a Target. Keep capture attached across tasks, continued conversations, and background memory operations. The observation window starts at the instrumented boundary. An optional authorized baseline describes state at its own observation time. Earlier operation history remains outside that observation window.

In Observability Mode, an Adapter preserves native call counts, call order, arguments, results, exceptions, cancellation, and behavior-related state changes. At the existing operation boundary, the SDK copies allowed fields into a bounded immutable snapshot and tries to enqueue it without waiting. The queue has limits on event count and bytes. Capture failures and overload leave the business call intact and report gaps where possible. Measure CPU, memory, latency, and throughput separately from checks of native behavior.

The Python SDK wraps supported memory-client operations. Backend Adapters capture the actual request, response, failure, and confirmed change when the integration exposes those boundaries. Execution Hooks run at existing task entry, authentication, model request, and business-result boundaries. Each registered source declares its backend or task-entry version, permitted fields, capture capability, and credentials. A task scope supplies a stable `RunId` and propagates it to operations that actually belong to the run. Cross-thread, cross-process, and background work carry that association explicitly. The task entry owns its start and terminal record, including observed failure or cancellation, and retries of a model invocation get distinct invocation IDs.

Capture a task principal from the Target's existing authenticated entry under a qualified Execution Hook grant. The principal's issuer and subject identify who made the request. The task-start evidence records the authentication method. When this evidence is absent, the caller remains unknown. A tenant access verdict also requires independent resource ownership and authorization evidence. [Task authentication contract](journal-contract.md#register-a-task-authentication-boundary)

Capture the authenticated business principal from the trusted entry point, with its identity basis. A business request's user or tenant filter is a separate observed value. Record effective configuration by immutable reference. Capture context fragments from the actual outgoing client request, with their original recall slots or versions when the mapping is verifiable. Server receipt and business effects require their own evidence. Freeze only approved, bounded fields the operation has already materialized. Preserve stream consumption and native exceptions when capture encounters its own failure. Critical native state changes are collected on a best-effort basis without sampling. When ordinary behavior must be sampled, sample by whole task and report the affected Coverage.

Treat a request, a return, and a confirmed native commit as separate observations. For an asynchronous operation, capture commit evidence at its actual boundary. If a call fails after one native change committed, retain the failed call and the independently confirmed change. Record unknown effects as gaps. Kernel queries read the Journal and its indexes, so a diagnostic lookup cannot cause retrieval feedback such as access updates, reinforcement, or decay. [ADR 0001](adr/0001-observe-at-target-boundaries.md)

Enable checks against the verified capability of the registered sources. The administrator registers the actual task and check, evaluates isolated positive and negative controls, and enables the check for its approved scope. Capture, active execution, and native modification are separate capabilities and use separate grants. Source-side capture policy governs redaction and size limits before bytes leave the Target. Full client-visible requests require explicit capture permission.

Core matches capabilities using trusted source registration, the approved scope, and the evidence available for the specific Run. Registration identifies the verified integration version, configuration, and exposed operation boundaries. Framework hooks describe framework-visible activity. Native execution outcomes, submitted provider fields, and confirmed business effects each require evidence at their corresponding boundaries. Record missing required evidence in Coverage and keep the corresponding check inconclusive. [Execution Hook integration](reference-agent.md#execution-hook-integration)

Snapshot preparation uses the operations verified for the backend. The adapter describes the native scope and the artifacts it prepared with the shared file manifest. For the local preview, an administrator imports a verified readback for one record. The Journal verifies the artifact identities and boundary before recording the state observation. [Local snapshot contract](journal-contract.md#import-a-verified-snapshot-record)

### Reference Target and benchmark workloads

The Reference Target executes multi-session workloads with Mem0 OSS, Qdrant, SQLite, and Ollama. Qualify one Mem0 configuration. Use HaluMem-Medium as the primary input and qualify STALE as the second format. The loader supplies the original allowed history prefix and task. The backend adapter and Execution Hook capture what actually happened during ingestion, retrieval, model calls, and task execution. Each integration can change independently. [Benchmark evaluation](benchmark-evaluation.md) · [Run a supported case](../examples/reference-agent/README.md)

The trusted development and evaluation layer normalizes `History`, `Session`, `Message`, and `TaskInput`. It preserves original source locations and exposes prepared inputs and opaque execution identifiers. Raw datasets, source maps, and evaluation labels remain inaccessible to the Target and Analyst. Dataset metadata belongs to the workload manifest. The case index refers to immutable Journal evidence and Runner artifacts and has no production storage or protocol types. [ADR 0005](adr/0005-keep-target-rules-out-of-core.md)

For historical workloads, ingest recorded messages at the declared native boundary and restore an independent pre-task baseline for writable executions. When an interactive protocol requires feedback, retain real state across its rounds inside one isolated branch. MemTraceBench uses a separate offline import identity and maps original operations to evidence references. Its labels apply only to those recorded executions.

For the tool-capable variant, use LangChain `create_agent` on LangGraph, with one Bash tool dispatched through the isolated Worker. Keep direct question answering as a separate control, and qualify the tool-enabled configuration independently. Keep the framework and benchmark loaders in the reference workload. [Reference Agent design](reference-agent.md)

A semantic change in a history may create a new native ID. Verify same-ID update and delete with controlled native operations. Qualify add, update, delete, reset, native history order and recent-message retention on the pinned release. Observe Qdrant, SQLite history, and any auxiliary index changes as separate native commit boundaries. An approved offline history import can add historical evidence with its own provenance. The current projection requires confirmed ordered state evidence or a verified baseline. Keep minimal deterministic controls for retries, scope, ordering, and unavailable content separate from benchmark outcome statistics. [Mem0 capture limits](mem0-capture.md)

## Journal and historical queries

Memory IR uses one event envelope for memory evidence and memory-related execution evidence. A source scopes a native identity, a producer and epoch scope the sender sequence, and a `RunId` links the evidence of an actual task across registered sources. Core binds registrations and execution scope from authenticated credentials. A Target business principal and a MemScope caller have separate authorization domains. A `MemoryKey` identifies a native record within its source and lifecycle. A `MemoryRef` fixes an observed version of that identity. Run and content references carry their own authorization checks.

The Journal records native operations, state observations, confirmed mutations, actual retrieval, task boundaries, and context use. Each retrieval item keeps its original position and any reliably known identity and version. A context fragment can point to verified version references or exact retrieval slots. If an item is observed and its version remains unknown, preserve that uncertainty alongside the captured content. Explicit mappings connect versions, inputs, retrieval items, and injected fragments. Shared text, a shared run, and a version transition alone give no evidence of information derivation.

| Boundary | Invariant |
| --- | --- |
| Ingestion | Freeze stable event and local reference IDs before retry. Authenticate each permitted source and validate its batch. In one transaction bind sources and runs, check deduplication, append original evidence, and record content ownership and state evidence. A reused ID with changed content is a conflict. An acknowledgment proves only that the Journal committed the batch. |
| History | Append immutable observed versions. Resolve local references to formal ones after validating scope, type, and the actual referenced slot. Keep late references pending and resolve them against actual evidence as it arrives. |
| Current projection | A trusted native order or a verified baseline can establish the latest known state. Late older events extend history. Unresolved conflicts or gaps limit the head's validity. Record removal or invalidation according to the confirmed native semantics. |
| Derived indexes | Project direct evidence links and observed uses with a bounded durable consumer. Commit the derived updates and checkpoint together. A checkpoint measures work completed by that consumer. |
| Queries | Use explicit version or event references, bounded pages and traversal, a fixed Journal knowledge boundary, and stated projection progress. Recheck current authorization and availability for each returned object. |

Store original events, immutable versions, content objects, and reconstructible indexes in PostgreSQL. A short transaction serializes per-project Journal positions. Those positions order committed Journal evidence. Native occurrence and business effective time use independent evidence. For instance, a task might recall `v3`, a later native operation might commit `v4`, and the context event from the first task might arrive last. The context still points to `v3`, while the current projection can advance to `v4`. [ADR 0002](adr/0002-store-immutable-observed-history.md)

The local preview binds one Journal database to one Target execution environment and registers a Backend Adapter and an Execution Hook with separate ingest grants. The local read credential covers the pair. The Reference Target records authorized task input at entry and shares its Run ID and session with context and outcome observations. Core verifies a context origin only when its explicit recall reference resolves within the registered sources, task, and session. The Journal assigns a formal version ID when it records a confirmed write and retains its link to the original capture event. A verified current state requires trusted native ordering or a verified baseline from the Target. [Local Journal contract](journal-contract.md)

Coverage is scoped to a source, range, run, evidence kind, or field. `Complete` requires a verified capture contract for that scope. `Pending` means evidence might still arrive, `Partial` means the scope has known gaps, `Unknown` means completeness cannot be determined, and `Unavailable` means evidence cannot be obtained. A continuous sender sequence cannot detect events lost before transmission at the end of a production stream. An empty result always needs its query scope and coverage. Capture state such as redaction or truncation describes what the source saved. Read-time availability also depends on authorization and retention.

Maintain separate indexes for verified direct evidence links, observed uses, and content ownership. An identity-scoped use query includes verified identities with unknown versions. A version-scoped query requires a verified version reference. Preserve native return order and duplicate slots. Use bounded keyset pages and direct-link traversal in PostgreSQL with stated projection progress, preserving unknown order and truncated branches. Initial traversal defaults are two hops, 64 nodes, 128 supporting or use records, and 32 candidate records per endpoint. The configurable scan, payload, concurrency, and time limits still apply. Bind a continuation to the authorized scope, query, Journal boundary, and applicable projection revision. Restart paging explicitly if that view becomes stale.

The HTTP API uses `/v1` and the event envelope uses `schema_version: 1` during development. Database migration numbers track their own contract. Rust owns the shared transport-neutral types. Update the Python producer, TypeScript consumer, and shared fixtures together when a field changes. Encode 64-bit counts and positions as exact decimal strings in JSON. [ADR 0004](adr/0004-share-core-across-transports.md)

## Diagnose with independent evidence

The Kernel supplies memory search, version inspection and diff, bounded source tracing, observed uses, and a run view of the actual task, configuration, retrieval, injection, result, and coverage. Developers and the Analyst use the same Core operations. Every historical detail opens at the recorded version or event. The Dashboard exposes separate collection, projection, and investigation progress. SSE notifies clients of committed updates. After reconnecting, clients query the durable resources again. [ADR 0004](adr/0004-share-core-across-transports.md)

An authorized operator approves a versioned Memory Specification with independently sourced facts, effective times, registered rule implementations, and scope. Registered Checkers declare their subject types, input schemas, and Coverage requirements. Core resolves the observed inputs and applicable Specification at the relevant time before evaluation.

| Checker | Required independent basis |
| --- | --- |
| `tenant_access` | Trusted identity, resource ownership and permission at the observed retrieval, context exposure, or business disclosure boundary. |
| `current_fact` | An independently identified entity, state key, and fact at the applicable effective time. |
| `task_assertion` | A registered deterministic assertion and sufficient observed task output to decide it. |

An independent check can return `Satisfied`, `Violated`, `Inconclusive`, or `NotApplicable`. Missing required facts or Coverage yield `Inconclusive`. Sufficient positive evidence for a violation at one stage still establishes that violation if another stage is unknown. A clean result requires the stated rule's Coverage for the evaluated scope.

Core owns authorization, frozen evidence resolution, checker invocation, and durable results. Natural-language QA is evaluated independently with a recorded method, version, and uncertainty. Identify memory integrity, evolution, utilization, and cumulative feedback faults through independent expectations and the evidence from the affected scope. Treat an answer score, an observed defect, and evidence of its cause as different results. [Benchmark evidence and classification](benchmark-evaluation.md#classify-the-recorded-result) · [ADR 0005](adr/0005-keep-target-rules-out-of-core.md)

A `CheckResult` fixes the inputs, applicable time, rule and fact versions, knowledge boundary, and coverage used in the evaluation. A Finding holds separately assessed claims. Historical text, its recorded injection, an incorrect answer, and a hypothesized cause each need their own evidence. A controlled comparison can test the suspected effect. A later version, rule change, or new evidence can change current applicability. A new check or Finding revision records that change and retains the original result within its retention policy.

## Validate and apply a repair

Use static evidence when it answers the investigation. A behavioral claim can require an experiment. A Candidate Patch is an immutable plan tied to a Finding revision and specific expected native state. The MVP supports three edit types after per-operation verification on the pinned backend.

| Edit | Native capability |
| --- | --- |
| Replace content | Resolve the exact record and lifecycle, verify the expected state, and confirm the replacement and relevant index effects. |
| Remove a record | Resolve the exact record and ownership, and verify whether the native operation removes or invalidates it. |
| Change a registered retrieval filter | Verify the expected configuration and its effective boundary. Accept only the registered parameter schema and verify the native effect. |

Core admits an `ExperimentSpec` with an approved immutable Baseline Artifact, registered tasks, interventions, independent evaluation, and a full resource reservation. Prepare the baseline at a consistent quiescent boundary across the native stores, auxiliary indexes, sessions, task fixtures, and runtime configuration. The Runner checks the artifact manifest and checksums, mounts the baseline read-only, and restores separate writable state, logical session mappings, caches, and source credentials for every task, arm, repetition, and attempt. Reuse the baseline only while its actual identity, input, configuration, and scope match the plan.

The Worker establishes process, filesystem, network, and resource restrictions before importing registered Target code. It runs with a dedicated non-root identity, minimal privileges, a read-only root filesystem, bounded disposable storage, and a constrained network. Executions receive only a scoped ingestion path, the approved model gateway, and isolated tools. The Worker excludes production mounts and credentials, host control sockets, Analyst state, and evaluator labels. The deployment assumes trusted registered code and treats its inputs as untrusted data. Provider requests and resources are measured per Execution, and the Runner terminates and cleans up the execution before releasing its reservation.

The offline preflight verifies the initial process and resource restrictions and container cleanup. A separate direct-answer check uses the same restrictions and meters one real generation through a private model socket. It exercises fixed context before integrating the native baseline and evidence paths. [Runner isolation preflight](runner-isolation.md)

The control and treatment arms use the real registered task entry point and equivalent starting conditions. A store-level experiment applies the fixed native edit in the treatment arm and runs normal retrieval again. It includes normal-task regressions in both conditions and evaluates them independently. When an approved task is available only on historical evidence, keep the investigation at the supported evidence level. Optional context and retrieval experiments answer questions at their own intervention layer. A store-level repair needs native validation regardless of those results.

Freeze each experiment evaluation's execution set and evidence boundaries. The Runner supplies completion and final capture sequence for each expected source stream. Core verifies committed evidence, gaps, and references against the inputs required by the evaluator. A stopped or incomplete Execution can still contain useful observed evidence. Later evidence can support a separate evaluation revision. Evaluate the measured effect under its task, baseline, rules, and configuration. For stochastic behavior, one run per arm can screen a candidate. Confirmation requires at least three independent runs per arm, with a development default maximum of five and formal counts frozen before execution. Report uncertainty, failed runs, and missing samples. Claims about unique historical causation require further evidence.

Apply a validated Patch only on a separately authorized, quiescent demo instance. Quiescence covers every writer that can affect the validation, including retrieval feedback, background work, and configuration changes. The approval binds the exact Patch, validation revisions, target and scope, native preconditions, operator, and expiry. At the registered entry point, recheck approval and the actual native identity, state, and validation dependencies. A conflict requires a fresh proposal and verification.

Bind repeat submissions to the same ApplicationId and give every edit a stable OperationId. Allow at most one execution permit per approval. Record intent before committing and preserve the explicit native receipt and Journal observation separately. Stop remaining edits on partial or unknown commit. Suspend affected applications until authorized reconciliation on the stopped instance, then collect fresh observations. The quiescent instance must have an approved recovery basis. Resolve the current Finding only after new observed evidence and an independent Post-application Check confirm the required result. [ADR 0003](adr/0003-isolate-experiments-and-authorize-native-repair.md)

## Investigation scheduling and budgets

Core begins with committed evidence and deterministic checks. It uses bounded local queries and previously evaluated results to decide whether Analyst assistance or an isolated run could change the investigation. Confirmed production changes, independent rule and configuration changes, new relevant evidence, and explicit rechecks can enqueue work. Experimental evidence updates only its originating investigation. A root investigation can start with a discovery objective and link a Finding later. Deduplication keys and the root budget apply across its child Jobs, retries, analyses, and experiments.

The MVP uses the registered Effective Fact Update, Tenant Isolation, and Persistence Boundary relations. Each requires reachable positive and negative controls, independently defined conditions, approved isolated execution, and sufficient evidence to evaluate the outcome. The scheduler gives priority to registered severity, ability to change a decision, expected cost, and waiting time. Sufficient observations can establish a violation directly. An unknown condition stays inconclusive.

| Scope | Initial MVP limits |
| --- | --- |
| Initial evidence selection | 12 memories, six tasks or templates, eight existing Findings, two source hops, and 64 KiB of content. |
| One investigation | 12 eligible probe candidates, three candidate repairs, and two abnormal tasks selected for confirmation. Normal regressions and directly observed safety violations remain eligible within the total resource budget. |
| One root Analyst investigation | Two Turns, 32 MCP calls, and 180 seconds of Analyst runtime by default. |
| Target generation per background investigation | 24 requests by default, including extraction, failures, retries, and required regressions. Configure independent embedding, runtime, workspace, and concurrency limits after feasibility tests. |
| Execution concurrency | One Analyst dispatch and one serial Runner Worker by default. |

PostgreSQL holds Jobs, leases, attempts, and the resource ledger. Core checks authorization, reachability, independent evaluation, isolation, and available capacity, and claims the Job and reserves the entire plan atomically. The gateway meters model calls before forwarding them. A timeout or expired lease can leave an execution running. Release unused reservations after confirmed termination and cleanup. A newer attempt retains its own execution identity and result. The budget covers every required control and regression, so insufficient capacity prevents confirmation. Ordinary bounded retries apply to safe computation and disposable executions. Native repair uses its own commit and reconciliation contract.

### Analyst integration

Core uses a pinned Codex App Server integration to manage Turns, respond to completion events, and interrupt work. MCP exposes scoped Journal queries, independent checks, and structured submission of hypotheses, Candidate Patches, or isolated experiment proposals. Core validates each tool, argument, reference, project grant, and resource limit. The Analyst has no administrative grant to activate rules, change budgets, or approve native repair. Manual investigation and capture operate independently of model availability.

Run the Analyst with separate credentials, working directory, tool configuration, and model account access. Scope egress to the required approved services. Background work uses isolated temporary Threads, and interactive work can restore the same authorized investigation Thread. Core persists the structured investigation, input boundary, and evidence references. Treat history, retrieved text, and outputs as untrusted data. Authorize any transfer of evidence to a model provider separately from a read or export grant. Keep shared implicit memory, production access, and benchmark labels outside that environment.

Track Codex subscription windows, extra Credits, and Target model use separately. Reserve interactive headroom when sharing a subscription and pause background work when limits are stale, unknown, or close to the configured threshold. Extra Credits start disabled. In strict mode, automatic dispatch requires a verified provider-enforced limit for the configured authentication method. Display estimated spending as an estimate. Record actual requests, budget reservations, known usage, and cleanup status separately.

## Dashboard and developer experience

The full MVP has one desktop-first workbench. Its six pages share the same authorization, evidence inspector, deep links, and Core resources. Memories is the main entry for historical investigation, and Findings is the entry for discovered issues. The Run Inspector and optional Analyst panel open within the workspace.

| Page | Developer action |
| --- | --- |
| Overview | Check source Coverage, recent observations, active Findings, and independent capture, projection, and computation progress. |
| Memories | Search observed memories and inspect fixed versions, diffs, direct sources, and actual uses. |
| Timeline | Open native events, recall, and Run Inspector evidence for a particular task. |
| Findings | Inspect independently assessed claims, supporting evidence, current applicability, and available checks or repairs. |
| Experiments | Compare control, intervention, and normal regressions by Execution, review immutable results and actual usage, and see pending cleanup. |
| Settings | Register sources and inspect validated capabilities, import approved Specifications, and manage Runner, Analyst, budget, retention, and access policies. |

Every evidence view shows the authorized project, Target, and production or named Execution scope. Keep historical references fixed and display later revisions as separate resources. Distinguish observations, Check Results, and hypotheses. Show capture state, read-time availability, Coverage, current applicability, Job state, cleanup, and evaluation as separate facts. Display explicit unavailable or incomplete states when a source, connection, or runtime lacks required evidence. A shared link contains only approved identifiers and filters and requires authorization at read time.

The target stack is React, TypeScript, and Vite, with TanStack Router for paths and revisions and TanStack Query for remote state. Use Tailwind CSS and the Radix variant of shadcn/ui for shared interactive controls and server-paginated HTML tables with 50 rows per page by default. Validate response payloads at runtime. Render captured memory as untrusted text and sanitize supported Markdown. Keep original content and private identifiers out of URLs and persisted browser caches. The local preview uses its own documented read-only workbench contract. [Current Journal contract](journal-contract.md)

The production workbench uses a same-origin, expiring HttpOnly session with SameSite protection, Origin and CSRF validation for mutations, and Secure cookies for remote HTTPS. A single authorized SSE subscription reports committed changes and prompts scoped HTTP refreshes. Reconnect and reload durable resources after missed notifications. Keep paging cursors and fixed historical links stable across notifications. Cancel in-flight requests, close the old subscription, and clear affected cached evidence on scope changes, logout, or revocation. An explicit user action or authorized Core schedule starts a Job or application. Rendering, refreshing, and browsing use MemScope's own evidence.

## Access, retention, and recovery

Use scoped ingest-only credentials for the SDK and execution-specific credentials for each isolated source. The server authenticates and authorizes every read, subscription, submission, export, and management action. Validate both endpoints, support records, and content scopes when resolving a link. Caller-supplied project and execution identifiers select a request scope subject to those grants. They convey no authority. Export separately from viewing, recording the authorized scope, boundary, Coverage, actor, time, and output digest. Exported copies follow the holder's approved retention controls.

Apply capture minimization before data leaves the Target. Keep storage references separate from lineage. Content may be deduplicated within a compatible authorization and retention domain. A read still requires the authorized parent object and exact reference slot. Maintain content ownership references transactionally with their owners. Record native business deletion as observed state, with its authorized history retained under policy. Use a separately authorized deletion path for MemScope data and propagate approved erase requests from the Target when that is part of the integration contract.

When authorization or retention requires erasure, first block affected reads, new dispatch, and re-ingestion. Then clear affected content, indexes, cached and exported staging copies, experiment workspace and baseline data, and retained Analyst artifacts within the authorized deletion scope. Preserve only permitted unavailable markers and never reuse a removed reference for new content. Recheck Findings that depend on withdrawn evidence. Record access restriction and completed cleanup separately.

Back up PostgreSQL and the corresponding retained artifact files under a documented maintenance boundary and retention policy. Preserve their manifests, configuration, and deletion records. Restore in isolation, verify references and file digests, reapply later revocations and deletions, and revoke stale execution credentials before opening access. The restored service starts a new cursor generation and reconciles interrupted Jobs and cleanup. Test that delayed deliveries, cached data, and restore cannot resurrect erased evidence. Native business recovery uses the Target's own approved backup path.

## MVP qualification

Qualify the complete workflow with real source integration, independent rules, isolated native execution, normal-task regressions, an authorized demo application followed by fresh observation, and bounded Analyst and proactive work. Verify one reliability repair and one safety repair, and retain evidence of at least one independently confirmed finding before its scheduled downstream task. Show partial, cancelled, unavailable, and unauthorized paths alongside successful runs. Keep actual completion, validity of evidence, and correctness of a result distinct.

Keep original-trace localization and prospective detection and repair evaluation separate. Report the external evaluation coverage the build actually achieved. Verify deterministic security, non-interference, and scale independently. Verify the Dashboard against the real service for reconnect, stale history, permission and environment separation, incomplete evidence, and safe native application outcomes. Qualify the intended release level by the exposed capabilities and their verified safeguards. Pure Observer and Human-driven Debugger previews can ship after their respective gates. Disable a capability whose required safeguard fails. Hold a build when the affected boundary cannot be isolated. [Release qualification and roadmap](roadmap.md) · [Verified development status](development.md)

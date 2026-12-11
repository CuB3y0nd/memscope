# MemScope architecture

MemScope helps engineers investigate the integrity, evolution, and use of persistent agent memory, including behavior that drifts as the agent accumulates experience. The MVP follows a fault from the Target's actual operations through independent checks, isolated native experiments, and separately authorized repair. This document describes the intended design. Consult development status and the Journal contract for verified behavior and runnable interfaces. [Development status](development.md) · [Current Journal contract](journal-contract.md) · [Roadmap](roadmap.md) · [Glossary](../GLOSSARY.md)

## System boundaries

Each decision has an explicit source of authority.

| Authority | What it establishes |
| --- | --- |
| Target | Actual native memory, retrieval behavior, and business state. |
| Memory Journal | Captured observations and their coverage at a known boundary. |
| Memory Specification | Approved business expectations and independent facts for a particular scope and effective time. |
| Core | Access, execution safety, budget, verification eligibility, and repair admission. |
| Isolated execution | Actual results under the tested configuration and intervention. |

The same evidence flow supports observation, investigation, and verification. The authorized apply path is a separate entry point inside the demo Target.

```mermaid
flowchart LR
    Target["Target · agent and native memory"] -->|Existing operation boundaries| SDK["Backend Adapter and Execution Hooks"]
    SDK -->|Asynchronous Memory IR| Core["MemScope Core · Kernel and evaluator"]
    Core --- Journal[("PostgreSQL · Journal and control records")]
    Rules["Approved MemSpec bindings and facts"] --> Core
    Core -->|Evidence and decisions| Web["Workspace and Setup"]
    Analyst["Restricted Codex Analyst"] <-->|Scoped MCP| Core
    Core -->|Admitted plan and budget| Runner["Isolated Worker"]
    Baseline["Read-only native baseline"] --> Runner
    Runner --> Sandbox["Independent Target copy"]
    Sandbox -->|Execution-scoped evidence| Core
    Runner -->|Completion, coverage, and usage| Core
    Web -->|Independent approval| Core
    Core -->|Verified edit plan| Apply["Authorized demo native entry"]
    Apply -->|Real native change| Target
```

The Kernel is the group of evidence and investigation operations in the Rust Core. PostgreSQL is the server's only persistent service dependency. It stores the Journal, diagnostic records, Jobs, and resource ledger. Immutable files associated with experiments use a registered artifact store. The server library assembles Core with HTTP, Server-Sent Events (SSE), and Model Context Protocol (MCP) transports and serves the static Web build. The `memscope-cli` crate owns the `memscope` executable and routes server startup, MemSpec formatting, and local administrative commands to their implementations. The protocol crate owns shared serialization types. The MemSpec crate owns pure compilation, evaluation, and conformance against those types. Core supplies authorized evidence and evaluation jobs. Python owns the SDK, native adapters, reference workload, and Runner. The independently provisioned Worker and restricted Codex runtime use credentials and state separate from the Target and from each other.

The product supports observation on its own. Human-driven debugging adds approved rules and a qualified Runner. AI-assisted debugging adds the Analyst to the same investigation after its scope, isolation, effective subscription, and spending controls pass verification. The Setup view exposes the capabilities that can actually operate in each deployment.

## Capture evidence during existing Target operations

Observability Mode starts when an operator registers and instruments a Target. Keep it attached across tasks, continued conversations, and background native operations. An approved state snapshot describes its own boundary. Use the first observed event, the capture contract, and any known gaps to establish the beginning of trustworthy history.

Backend Adapters observe native inputs, results, failures, confirmed changes, actual recalls, and the real source-to-write mapping when the backend exposes one. Execution Hooks observe the trusted task entry, actual model client request, and business result or terminal boundary. A Run identifies an actual task and links registered sources within their authorized Target and execution scope. Bind authenticated business principals from the trusted application entry. Treat a user-supplied tenant or user filter as a separate observed value. Propagate task association explicitly across processes and background work.

Freeze approved fields while the original operation has them. Enqueue bounded immutable snapshots without waiting for network, ingestion, or analysis. Preserve native calls, arguments, results, exceptions, streaming, and state effects. Treat a request, return, and confirmed commit as separate facts. An asynchronous change needs evidence at its actual commit boundary. An operation may fail after making a partial native change, so keep each independently confirmed commit and the failure. The Journal serves investigation reads without exercising native recall. Compare capture enabled and disabled at fixed task boundaries and separately measure latency, CPU, memory, throughput, contention, and provider effects. [Observation ADR](adr/0001-observe-at-target-boundaries.md)

Source policy governs redaction, field selection, and bounded capture before data leaves the Target. Full client-visible requests require explicit approval. Preserve authorized fields within the declared capture and storage budgets, and mark actual redaction, truncation, or unavailable data. Apply display previews independently of storage. Bound event count and bytes. Prioritize critical native changes without sampling them. If ordinary behavior must be sampled, sample complete tasks and report the affected coverage. Protect normal business calls during collector failures or overload. Loss before enqueue and an unobserved tail after process exit remain possible.

Capabilities come from the registered integration, exact version and configuration, qualified operation semantics, and actual authorized scope. Derive evidence sufficiency from the observed records for each subject. Capture, side-effect-free state export, isolation, and exact native modification are independent qualifications. Core uses the approved registrations directly. Integration stays lightweight through backend-specific wrappers and hooks, with no general plugin interface or capability negotiation protocol.

### Reference Target and benchmark workloads

The Reference Target runs actual Mem0 OSS with Qdrant, SQLite history, and Ollama. HaluMem-Medium supplies the primary extraction, update, and task workloads. STALE tests a second source format and implicit conflict handling. Use the same native stack and task entry across loaders. Use a separately qualified limited feedback workload for cumulative drift. Import MemTraceBench as original offline traces with their own identities. Existing annotations apply only to the executions that produced them. [Benchmark evidence policy](benchmark-evaluation.md) · [Reference Target](reference-agent.md)

Trusted preparation supplies original permitted history prefixes and task inputs to the Target. Keep raw datasets, source maps, and hidden evaluation labels outside Target, Analyst, and Worker access. Historical workloads restore independent pre-task baselines as needed. Interactive workloads retain the actual feedback state across tasks inside one isolated arm. An independent evaluator distinguishes memory faults, normal behavior, non-memory errors, and inconclusive results. A benchmark task label only selects a scenario. A rerun requires its own evidence and outcome. [Benchmark isolation ADR](adr/0005-keep-target-rules-out-of-core.md)

Qualify native recall order, writes, update, removal, and any optional exact create on the pinned Mem0 configuration. Use controlled native operations for exact lifecycle properties. Evidence of a changed fact in a conversation can lead to a fresh native ID. Record the native behavior that occurred. Use the original session time as permitted historical input and preserve actual native timestamps at their own boundaries. [Mem0 capture](mem0-capture.md) · [Mem0 feasibility](mem0-feasibility.md)

## Journal and historical queries

Memory IR represents memory-specific evidence and the execution evidence required to interpret it. It preserves backend semantics while providing shared typed references for operations, memory versions, capture content, and actual runs. The observation types cover operation, state observation, mutation, retrieval, recall state, task entry, context use, task result, and configuration change. A task event is evidence about execution. A memory version records an observation of a native memory identity.

A `MemoryKey` identifies a record within a source and native lifecycle. A `MemoryRef` fixes an immutable observed version of that record. Bind producer sequences to source, producer, and epoch. Scope references to authenticated identities and validate the actual object and slot they name. Preserve direct version transitions only when qualified native order identifies both versions. Preserve derivation only when observed evidence maps a particular input to a particular output. Capture actual recall positions and duplicate hits, even when identity or version remains unknown. Record the origin of a model request fragment only when the mapping is verifiable. A shared RunId establishes association within that run.

Journal positions order committed observations and bound historical knowledge. Verified native occurrence, native creation and modification, source session time, observed and received times, and independent business effective time answer different questions. The native projection can report Known, Deleted, or Unknown. It advances through qualified native order and approved state observations, with conflicts and gaps retained. A verified state snapshot has its own observation time and scope. This observational state is distinct from an executable baseline artifact. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

| Boundary | Invariant |
| --- | --- |
| Ingest | Recheck source rights and deletion policy inside the transaction. Allocate positions under the project's cursor lock. Append confirmed state evidence, authorized content ownership, and unresolved slots with the observations. Commit each batch as a unit and acknowledge only committed positions. An invalid event rolls back the batch with its position and a stable reason. |
| History | Keep exact observed versions and original references. Stage late references as unresolved. Complete their bindings only after validating kind, scope, and actual reference slot. |
| Projection | A bounded durable consumer commits resolved links, usage indexes, outstanding work, and the checkpoint through the fully processed prefix. Gap reports, late bindings, and rights changes can schedule reevaluation without another Target event. |
| Queries | Use bounded keyset pages and direct-link traversal at an explicit knowledge and projection boundary. Recheck authorization and availability for every result. Bind continuation to scope, query, projection and restore generation, and reject stale use explicitly. |

Coverage states are Complete, Pending, Partial, Unknown, and Unavailable for declared sources, event kinds, fields, ranges, and runs. Complete requires a qualified contract and the applicable boundary. A continuous sequence or an empty query cannot establish completeness for an open-ended source. A finite Runner execution can close declared producer streams with an authenticated completion manifest. Check that the Journal holds those records and that the required fields were captured. A complete transport range alone leaves unqualified native operations outside coverage.

SDK retries reuse frozen event IDs and canonical payloads. A conflicting payload fails the batch. A retry acknowledges existing positions only while current authorization and deletion rules permit it. SDK recovery isolates malformed events and resubmits eligible frozen observations without replaying the task. A late reference can remain unresolved while its original observation is committed.

The Kernel exposes authorized memory search, exact history and version diff, bounded direct provenance, actual uses, and task evidence. Keep native retrieval order distinct from Journal search candidates. Report missing or erased evidence, insufficient permission, unsupported operations, and transient failures with stable outcomes. Use scoped indexes and bounded reads in PostgreSQL. Keep historical subjects, query progress, native chronology, and typed gaps visible across all transports. Use `/v1` and event `schema_version: 1` under the development contract. Coordinate the Rust protocol, Python and Web consumers, schema, and fixtures for shared changes. [Shared operations ADR](adr/0004-share-core-across-transports.md)

## Diagnose with independent evidence

MemSpec is the executable business correctness contract. Administrators approve a versioned module, a rule binding for a real subject and evaluation boundary, and the provenance and validity of its independent facts. Rules use typed fields of actual observation events and approved snapshot or evidence views. A typed primitive resolves references, authorization, facts, and evidence with their recorded coverage. The same rule can be assessed at an event, genuine task completion, or qualified checkpoint as specified by its binding. A task result alone leaves pending asynchronous writeback and snapshot requirements open. [MemSpec](memspec.md) · [MemSpec ADR](adr/0006-adopt-memspec-for-independent-checks.md)

Core records each independent check as Satisfied, Violated, Inconclusive, or Not Applicable. A check fixes the rule, subject, time, knowledge boundary, coverage, and evidence. Use three-valued truth when coverage, authorization, or an independent fact is missing. A passing check holds for that rule and its scope. Preserve independently supported violations and surface conflicting authorities. Derived Memory Assessments describe applicability of checks to specific evidence and a declared boundary. The native projection retains its separate physical state meaning.

A semantic atom can use a separately authorized, bounded independent evaluator with approved criteria, scoped evidence, and recorded method and version. This evaluator has no production tools or shared Analyst session. Keep hidden evaluation data separate from the Analyst and Target. Core retains system checks for authorization, safety, resource limits, native commits, and verification aggregation. [MemSpec](memspec.md)

A Finding groups individually assessed claims against a real subject. For example, a stale record entered the model request, a rule identified a violation, and the record explains the bad response are three claims with different evidence requirements. Analyst proposals begin as hypotheses. Core derives durable assessments from permitted evidence, including contradictory and missing evidence. Revision and dependency tracking preserve historical results while reopening current work when relevant evidence, facts, rules, or configuration change. Resolution requires fresh observation and independent checks for the required current claims.

## Validate and apply a repair

A Candidate Patch is immutable data for exact native `ReplaceContent` or `Remove`, with conditional `Create` only when the backend proves precise creation. Replacements and removals bind the expected native identity, version, and necessary physical preconditions. Creation binds an approved native scope, current absence evidence, persistence obligation, and authoritative source. Qualify scope, content, duplicates, identity assignment, index effects, and unknown outcomes per operation. Execute the same qualified adapter semantics through separately registered local entry points for experimentation and demo application. The MVP performs native store interventions. Use historical evidence to diagnose retrieval, context, or application mechanisms, and report mechanism defects as such.

Prepare a single complete cold baseline from an approved quiescent test instance. Freeze the materialized native indexes, memory and history stores, behavior-relevant task state, and dependency and identity mappings. The manifest binds actual source scope, consistency cut, configuration, per-file integrity, and the associated Journal boundary. A captured state observation supports evidence checks. Native restarts require the complete executable artifact. Secure and qualify the restore in a disposable copy before admitting an experiment. Take observer-sensitive state measurements at qualified side-effect-free boundaries or from verified separate observation copies.

The Runner restores a fresh physically independent state for every workload, arm, repetition, and attempt. Probe copy-on-write file cloning on the actual paths with Linux `FICLONE` and verify write independence. Auto mode uses an independent ordinary copy only when the probe explicitly identifies unsupported cloning. Stop and clean up on strict clone failure. Permission, space, integrity, and unexpected storage errors require their own resolution. Record the actual clone mode and costs. Run the same registered Target entry with isolated network, credentials, services, mutable files, and controlled model gateway. Preserve sequential feedback within a multi-task workload. Keep each restored lifecycle and capture source separate from production. [Isolation and repair ADR](adr/0003-isolate-experiments-and-authorize-native-repair.md)

The verified component preflight covers the offline process restrictions and a single scoped real model request. Native state restoration, embedding, and sealed Journal evidence have separate acceptance. [Runner isolation preflight](runner-isolation.md)

Freeze the tasks, checkpoints, state, behavior and safety check slots, repetitions, and budget before execution. Compare runs from the same approved baseline and configuration. Verify actual native conditions and evaluate concrete state, behavior, and safety slots against fixed rule or fact versions. Keep control and treatment semantics explicit. A control can reproduce a preregistered business violation inside isolation. System isolation and authorization apply to every arm. An unavailable slot or failed run stays visible and cannot satisfy a required check. Freeze the actual experiment evidence inputs and checks by revision so late evidence can produce a new review without changing the prior result. A positive effect establishes what happened under the tested intervention and conditions. Runner completion, SDK evidence reception, evaluation, and authorization are separate conditions for application.

The MVP permits application to a separately authorized, quiescent demo instance. The entry point rechecks the specific immutable plan, approval, current authority, validation dependencies, and real native preconditions. Record intent before writing and distinguish actual commit from new Journal observation. Stop on partial or unknown outcome and keep reconciliation separate from retry. Apply only the original approved edit plan. On fresh evidence, assess required state and behavior separately. A successful state check can precede a still-pending behavior check. Resolve a Finding only after the required current claims pass. [Isolation and repair ADR](adr/0003-isolate-experiments-and-authorize-native-repair.md)

## Investigation scheduling and budgets

Route approved rule bindings from committed operation events, closed tasks, and qualified checkpoints. Process incrementally with durable work and dependency invalidation. Admit the Analyst only when it can resolve an actionable evidence question or decision inside declared authority and budget. Admit an independent semantic evaluator when the open work is a qualified semantic atom. Use bounded manual exploration on isolated instances for unresolved hypotheses. Measure early discovery against preregistered subsequent tasks and independent evidence.

Use a shared durable root and global ledger for reservation, actual provider charges, retries, repetitions, regression runs, and separately metered evaluation. Initial automatic investigations allow one active Analyst and one active Worker. The default root caps are two Analyst turns and 24 Target generation requests, including extraction, retries, and regression. Core separately meters semantic evaluation and enforces its own request, token, spending, and time limits. Bound evidence payloads, requests, model and embedding calls, tool calls, active jobs, storage, and wall time. Allocation failure pauses optional investigation and leaves capture independent. Retain relevant reservations and execution capacity until the provider and Worker confirm cleanup. Report terminal execution and unresolved cleanup separately. Extra Codex Credits require explicit administrator approval and a hard, auditable limit.

### Analyst integration

The Analyst uses Codex App Server JSON-RPC for session and turn lifecycle. Core owns the product adapter in its Analyst module. The restricted runtime has its own identity, isolated container, authentication and configuration home, network allowlist, and investigation workspace. MCP carries authorized debugging tool calls. Persist investigation facts and proposals in Core so a background turn can restart from evidence without shared thread state. Only scoped investigation evidence may enter its thread. Keep persistent agent memory disabled. Require explicit authorization for provider egress and independently check shell, network, and tool boundaries. Keep a human investigation possible when the AI is unavailable.

Use temporary background Threads and keep interactive Thread resumption within one investigation after reauthorization. Verify the supported ChatGPT login or API-key mode and provider egress separately. Protect interactive account capacity. Pause automatic dispatch on stale, unknown or changed quota. Credits default off. Verify provider-enforced hard limits before strict automatic dispatch. Estimation needs separate authorization, trusted rates and usage.

The MVP MCP surface uses 13 tools. It includes `list_findings`, `get_finding`, `search_memories`, `inspect_evidence`, `list_memory_versions`, `diff_memory_versions`, `trace_memory_sources`, `list_memory_uses`, `evaluate_rule`, `report_hypothesis`, `propose_patch`, `submit_experiment`, and `get_experiment`. Inspect uses closed, typed references and bounded content access. Rule evaluation is limited to approved public, compatible bindings. Hypothesis and experiment submission go through Core admission. The authorized repair entry point is separate. [Shared operations ADR](adr/0004-share-core-across-transports.md)

## Workspace and Setup

Workspace opens a Finding inbox and one investigation view. Overview presents concrete claims, checks, confidence limits, and next actions. Evidence shows bounded relationships, versions, recall slots, actual model context, and a task timeline. Every displayed link has an observed or independently checked basis. Use a shared Inspector to open evidence from any view. Evidence lookup supports authorized manual investigation even before a Finding exists. Verification aligns the exact Patch and native diff, actual experimental arms and required checks, approval, and fresh observations.

Setup exposes Connection, Rules, and Runtime & Limits. Show verified capture and missing capabilities, approved rule bindings, and current execution, budget, and isolation status. Operators manage rule sources, compilation, and fact imports through registered development or administrative tooling. The Web interface relies on Core for permitted actions and rejection reasons.

Use React, strict TypeScript, Vite, pnpm, Tailwind CSS, shadcn/ui with Radix, TanStack Router, and TanStack Query. Keep local evidence graphs bounded, with labeled edges and an accessible list. Use SVG and CSS by default. Use a single graph path. Verify focus and keyboard access, primary investigation and approval flows, and a narrow and projector-readable layout with real browser tests.

The same-origin Web session uses HttpOnly cookies with Secure under TLS and appropriate SameSite, Origin and cross-site request forgery (CSRF) checks for state changes. Treat SSE as a permission-checked invalidation signal and refetch durable state after changes or reconnect. Close subscriptions when their scope is revoked. Key in-memory query state by session, project, permission scope, evidence boundary, and resource. On logout, revocation, or deletion, cancel applicable in-flight reads and clear affected caches and selected evidence. Prevent late responses from repopulating them. Render untrusted content as text and keep sensitive bodies, queries, and credentials out of URLs, logs, and persistent browser caches. [Security policy](../SECURITY.md)

## Access, retention, and recovery

Keep business principal, observation-source, browser, Analyst, Runner, evaluator, and repair identities distinct. Check project, scope, object, and actual parent field for each read and action. Bind content ownership and its retention to the authorized reference slot. Approve provider egress separately. Use explicit rights for state export, rule admission, and application. An Analyst hypothesis, an experiment result, and a valid content ID each carry only their own authority.

Retain immutable references to explain historical observations within policy. Report expired, redacted, missing, or deleted content distinctly. Withdraw access to affected scopes before retryable cleanup of raw, derived, cached, and artifact data. Apply deletion and revocation markers during ingest, import, and restore so old copies cannot revive access. Confirm the content owners, affected results, and recovery copies before claiming deletion completion.

Use consistent, administrator-provisioned MemScope database and artifact backups, separate from native Target baselines. Restore in isolation, verify references and permissions against current deletion and revocation records, invalidate stale execution authority, and issue a fresh restore generation for cursors and checkpoint consumers. Report recovery gaps and leave unknown Jobs held for reconciliation. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

## MVP qualification

Qualify ordinary capture and native semantics, independent MemSpec checks, authorized evidence and Analyst runtime, exact cold restore and controlled execution, and the complete Workspace workflow. Compare the same workload with no instrumentation, SDK only, SDK with background analysis, and SDK with isolated experiments. Report native behavior and resource effects separately. The additional SDK p95 latency target is the greater of 5% of baseline or 5 ms. Journal tests measure ingestion, index progress, queries, and growth at 1K, 10K, and 100K events, with the hardware and workload stated. Keep normal, non-memory, unknown, denied, stale, partially committed, and failed outcomes in the acceptance evidence. Holdout benchmark and formal labels remain independently controlled. Build the demo from a reproduced memory fault, an approved patch, native verification, and new independent observations. Report the limits of the demonstrated evidence. [Roadmap and release criteria](roadmap.md) · [Benchmark evidence policy](benchmark-evaluation.md)

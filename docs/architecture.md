# MemScope architecture

MemScope helps engineers investigate the integrity, evolution, and use of persistent agent memory, including behavior that drifts as the agent accumulates experience. The MVP follows a fault from the Target's actual operations through independent checks, isolated native experiments, and separately authorized repair. This document describes the intended design. Consult development status and the Journal contract for verified behavior and runnable interfaces. [Development status](development.md) · [Current Journal contract](journal-contract.md) · [Roadmap](roadmap.md) · [Glossary](../GLOSSARY.md)

## System boundaries

Each decision has an explicit source of authority.

| Authority | What it establishes |
| --- | --- |
| Target | Actual native memory, retrieval behavior, and business state. |
| Memory Journal | Captured observations and their coverage at a known boundary. |
| Independent business authority | Approved check settings, independent inputs, and historical read permissions for a particular scope and time. |
| Core | Access, execution safety, budget, verification eligibility, and repair admission. |
| Isolated execution | Actual results under the tested configuration and intervention. |

The same evidence flow supports observation, investigation, and verification. The authorized apply path is a separate entry point inside the demo Target.

```mermaid
flowchart LR
    Target["Target · agent and native memory"] -->|Existing operation boundaries| SDK["Backend Adapter and Execution Hooks"]
    SDK -->|Asynchronous Memory IR| Core["MemScope Core · Kernel and evaluator"]
    Core --- Journal[("PostgreSQL · Journal and control records")]
    Checks["Approved check settings, inputs, and historical permissions"] --> Core
    Core -->|Evidence and decisions| Web["Workbench"]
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

The Kernel is the group of evidence and investigation operations in the Rust Core. PostgreSQL is the server's only persistent service dependency. It stores the Journal, diagnostic records, Jobs, and resource ledger. Immutable files associated with experiments use a registered artifact store. The server library assembles Core with HTTP, Server-Sent Events (SSE), and Model Context Protocol (MCP) transports and serves the static Web build.

The `memscope-server` crate starts the HTTP listener and hosts separate executables for private worker requests and scoped investigation MCP. The browser has no channel to choose commands, database connections or files. The protocol crate defines transport-neutral evidence and requests. Core resolves approved checks and validates independent judgments. Python owns instrumentation, the benchmark application and the native Runner. A separate executor holds the one-use demo authorization. The Target receives none of the private expectations or approval credentials.

The product supports observation on its own. Human-driven debugging adds approved checks and a qualified Runner. AI-assisted debugging adds the Analyst to the same investigation after its scope, isolation, effective subscription, and spending controls pass verification. The Settings view exposes the capabilities that can actually operate in each deployment.

## Capture evidence during existing Target operations

Observability Mode starts when an operator registers and instruments a Target. Keep it attached across tasks, continued conversations, and background native operations. An approved state snapshot describes its own boundary. Use the first observed event, the capture contract, and any known gaps to establish the beginning of trustworthy history.

Backend Adapters observe native inputs, results, failures, confirmed changes, actual recalls, and the real source-to-write mapping when the backend exposes one. Execution Hooks observe the trusted task entry, actual model client request, and business result or terminal boundary. A Run identifies an actual task and links registered sources within their authorized Target and execution scope. Bind authenticated business principals from the trusted application entry. Treat a user-supplied tenant or user filter as a separate observed value. Propagate task association explicitly across processes and background work.

The Python SDK observes existing clients through `MemScope().instrument(*components)`. The deployment supplies one SDK token and optionally overrides the loopback Journal origin. Core exchanges that token for the allowed source write credentials and approved execution field policy. The SDK matches actual clients to qualified adapters in the application process and reuses an attachment for the same instance. Each local deployment registers one memory backend and one execution source. Missing grants, unsupported clients and ambiguous attachments leave native behavior usable and limit capture. Check settings, independent inputs and Runner authority remain outside the SDK.

A task decorator or Task Scope records one entry and one observed terminal outcome. Authorized field mappings supply actual task input, trusted identity, session, and business time where available. Nested work shares the observed task unless the application establishes a separate task. Record each distinct model invocation at its actual visible request boundary. The application's return or terminal hook establishes the task result. A Context Builder can provide explicit text spans and original recall objects and slots. The SDK maps these to immutable observations only within the actual task and request. Transformed requests, missing origins, and unobservable server-side inputs limit mapping coverage.

Freeze approved fields while the original operation has them. Enqueue bounded immutable snapshots without waiting for network, ingestion, or analysis. Preserve native calls, arguments, results, exceptions, streaming, and state effects. Treat a request, return, and confirmed commit as separate facts. An asynchronous change needs evidence at its actual commit boundary. An operation may fail after making a partial native change, so keep each independently confirmed commit and the failure. The Journal serves investigation reads without exercising native recall. Compare capture enabled and disabled at fixed task boundaries and separately measure latency, CPU, memory, throughput, contention, and provider effects. [Observation ADR](adr/0001-observe-at-target-boundaries.md)

Source policy governs redaction, field selection, and bounded capture before data leaves the Target. Full client-visible requests require explicit approval. Preserve authorized fields within the declared capture and storage budgets, and mark actual redaction, truncation, or unavailable data. Apply display previews independently of storage. Bound event count and bytes. Prioritize critical native changes without sampling them. If ordinary behavior must be sampled, sample complete tasks and report the affected coverage. Protect normal business calls during collector failures or overload. Loss before enqueue and an unobserved tail after process exit remain possible.

Capabilities come from the registered integration, exact version and configuration, qualified operation semantics, and actual authorized scope. Derive evidence sufficiency from the observed records for each subject. Capture, side-effect-free state export, isolation, and exact native modification are independent qualifications. Core uses the approved registrations directly. Integration stays lightweight through backend-specific wrappers and hooks, with no general plugin interface or capability negotiation protocol.

### Benchmark Agent and workloads

The Benchmark Agent combines the OpenAI Agents SDK with real Mem0 OSS, Qdrant, and SQLite history. It uses llama.cpp for local extraction, embedding, and answers through the OpenAI-compatible API. The application owns native ingestion, fixed recall, and placement of current recall. Agents SDK owns model turns, function dispatch, and local SQLiteSession history with cloud tracing off. The same bounded JSON Lines entry serves development, demonstration, and Runner. The active workloads use [local scenarios](../benchmarks/README.md) classified by memory problem. They need no dataset loader. [Benchmark evidence policy](benchmark-evaluation.md) · [Benchmark Agent](benchmark-agent.md)

Scenario preparation supplies authorized user turns, session boundaries, and follow-up intent. A controlled extraction is bound to one exact input and still passes through the native writer. The application, Analyst, and Reviewer receive their normal inputs. Hold private expectations outside the Target and ordinary investigation. A fresh run requires its own recorded evidence. [Benchmark isolation ADR](adr/0005-keep-target-rules-out-of-core.md)

The Benchmark Agent starts with no tools. It can advertise a single Bash tool given a separately qualified Sandbox. The model decides whether to call it and the existing Target execution path records the actual operation. The Sandbox runs outside the Target and its native memory services with independent filesystem, network, resource, and cleanup boundaries. The Runner separately qualifies the environment that executes approved application code. [Sandbox qualification](runner-isolation.md#qualify-the-sandbox)

Qualify native recall order, writes, update, removal, and any optional exact create on the pinned Mem0 configuration. Use controlled native operations for exact lifecycle properties. Evidence of a changed fact in a conversation can lead to a fresh native ID. Record the native behavior that occurred. Use the original session time as permitted historical input and preserve actual native timestamps at their own boundaries. [Mem0 capture](mem0-capture.md) · [Mem0 feasibility](mem0-feasibility.md)

## Journal and historical queries

Memory IR represents memory-specific evidence and the execution evidence required to interpret it. It preserves backend semantics while providing shared typed references for operations, memory versions, capture content, and actual runs. The seven [runtime observations](../crates/memscope-protocol/src/observation/mod.rs) cover operations, state observations, mutations, retrievals, task entry, context use and task results. Reconstruct recall and configuration context from actual evidence. The comparison compiler owns its separate vocabulary. A task event is evidence about execution. A memory version records an observation of a native memory identity.

A `MemoryKey` identifies a record within a source and native lifecycle. A `MemoryRef` fixes an immutable observed version of that record. Bind producer sequences to source, producer, and epoch. Scope references to authenticated identities and validate the actual object and slot they name. Preserve direct version transitions only when qualified native order identifies both versions. Preserve derivation only when observed evidence maps a particular input to a particular output. Capture actual recall positions and duplicate hits, even when identity or version remains unknown. Record the origin of a model request fragment only when the mapping is verifiable. A shared RunId establishes association within that run.

Resolve a returned version using the original native response and a comparable completed write in the same registered storage lifetime. Preserve both the hit and the submitted fragment when the write cannot be identified. A verified use proves exposure at one invocation. To establish influence, compare independent executions. Keep requested model identity on the call and the effective model profile with the experiment. Neither belongs to the identity of a memory. [Memory IR decisions and tests](memory-evidence.md) · [Immutable history](adr/0002-store-immutable-observed-history.md)

Journal positions order committed observations and bound historical knowledge. Source message time identifies the original interaction. Business time is the reference actually used by the Target, with a resolvable evidence basis and the original date or instant precision. Preserve native creation, modification and expiry times, physical occurrence and observation, server receipt, and independent fact validity as separate evidence. Exact-time checks remain inconclusive when only a date is available. The native projection can report Known, Deleted, or Unknown. It advances through qualified native order and approved state observations, with conflicts and gaps retained. A verified state snapshot has its own observation time and scope. This observational state is distinct from an executable baseline artifact. [Immutable history ADR](adr/0002-store-immutable-observed-history.md) · [Business time ADR](adr/0007-verify-business-time-against-captured-input.md)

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

Approved check settings determine what to examine. A registered evidence profile identifies the actual observation and the evidence it can supply. The operator chooses a name, a question, a source and a trigger in Workbench. A preset provides a starting question over a supported profile. Core verifies the exact approved revision and evidence before evaluation. The comparison with the historical implementation uses a separate Git revision. [Check API](journal-contract.md#prepare-and-run-a-check)

Select the subject by actual `EventRef` before resolving independent inputs. A state check uses the anchor of a qualified `StateObserved` manifest across batches. A task result leaves asynchronous writeback, capture completion, and state requirements open. A decision-specific check needs a verified mapping to the actual invocation. If the mapping is missing, leave its slot inconclusive and assess other exposures independently. A full-context check requires complete authorized text covering all relevant sources. A structured request and its injected fragments can still support narrower checks on mapped memory use.

For checks with independent references, an authorized evaluator supplies a frozen collection and records its provenance. Core binds the approved data revision to the actual event. Historical read permissions require independent evidence of the principal, resource and validity interval. A task owner alone cannot establish a particular native read.

Each `CheckResult` records one of `Satisfied`, `Violated`, `Inconclusive`, or `NotApplicable`. Fix the approved check, event, time, knowledge boundary, input and permission revisions, coverage, and supporting evidence. Preserve independent violations and conflicting authorities. Derive a Memory Assessment only when the evidence supports a claim about that specific version. A collection violation alone cannot identify the faulty record. The native projection retains its separate physical state meaning.

A semantic check can use a separately authorized, bounded independent evaluator with the approved question, scoped evidence, and recorded method. This evaluator has no production tools or shared Analyst session. Keep hidden evaluation data separate from the Analyst and Target. Core retains system checks for authorization, safety, resource limits, native commits, and verification aggregation.

A Finding groups individually assessed claims against a real subject. For example, a stale record entered the model request, a check identified a violation, and the record explains the bad response are three claims with different evidence requirements. Analyst proposals begin as hypotheses. Core derives durable assessments from permitted evidence, including contradictory and missing evidence. Revision and dependency tracking preserve historical results while reopening current work when relevant evidence, facts, rules, or configuration change. Resolution requires fresh observation and independent checks for the required current claims.

A source-fidelity check resolves the exact committed memory and the ordered inputs that supplied it. The preset asks whether those inputs support the claim and its qualifications. An edited question uses the same admitted evidence and is evaluated as a condition about the write. The independent reviewer receives only the frozen request. With the [deployment grant](checks.md#review-a-write-in-workbench) a local operator can review public writes directly in Workbench. A reference answer or supporting annotation alone creates no recall obligation.

| Memory problem | Candidate trigger | First question and required evidence |
| --- | --- | --- |
| Integrity | An extraction or synthesis commits a version. | Does the stored claim preserve the meaning, attribution, scope, and qualifications of its source? Use the actual version and verified direct inputs. Establish any stronger trust or completeness obligation independently. |
| Evolution | A record is replaced, merged, deleted, or invalidated. | Did the verified change leave the applicable state correct, including facts that should survive? Use before and after state at a qualified native boundary, effective time where relevant, and an independent expectation. |
| Utilization | An actual model request includes memory. | Was the applicable memory selected and used at the right time and in the right scope? Use returned recall slots, submitted fragments, the task, and the required use condition. Inspect the recorded outcome separately for a behavioral claim. |
| Cumulative behavioral drift | An output feeds a later memory write. | Does the feedback amplify an error across repeated uses? Use verified output, input, write, and use links over successive rounds, plus a matched trajectory and independent behavior checks. |

Integrity compares a statement with the inputs that supplied it. Evolution
compares the new state with the prior state and the authorized change. An
update can faithfully record a new fact and still remove an unrelated fact
that should survive. A single write can also violate both checks.

Source fidelity is the initial registered profile. **Memory State Evolution**
checks a narrower part of the evolution row. A deployment registers a
trusted change entry. Core resolves the notice from the write's actual
task and verifies the prior native version. A proven native creation
receives an independent check of its notice and new body. Updates also
require the verified predecessor. Missing evidence stays inconclusive.
[State evolution control](research/state-evolution.md)

## Validate and apply a repair

A Candidate Patch binds an ordered set of exact replacements to a verified native baseline. Deletion and creation are separate backend capabilities and are outside this application path. Replacements and removals bind the expected native identity, version, and necessary physical preconditions. Creation binds an approved native scope, current absence evidence, persistence obligation, and authoritative source. Qualify scope, content, duplicates, identity assignment, index effects, and unknown outcomes per operation. Execute the same qualified adapter semantics through separately registered local entry points for experimentation and demo application. The MVP performs native store interventions. Use historical evidence to diagnose retrieval, context, or application mechanisms, and report mechanism defects as such.

Prepare a single complete cold baseline from an approved quiescent test instance. Freeze the materialized native indexes, memory and history stores, behavior-relevant task state, and dependency and identity mappings. The manifest binds actual source scope, consistency cut, configuration, per-file integrity, and the associated Journal boundary. A captured state observation supports evidence checks. Native restarts require the complete executable artifact. Secure and qualify the restore in a disposable copy before admitting an experiment. Take observer-sensitive state measurements at qualified side-effect-free boundaries or from verified separate observation copies.

The Runner restores a fresh physically independent state for every workload, arm, repetition, and attempt. Probe copy-on-write file cloning on the actual paths with Linux `FICLONE` and verify write independence. Auto mode uses an independent ordinary copy only when the probe explicitly identifies unsupported cloning. Stop and clean up on strict clone failure. Permission, space, integrity, and unexpected storage errors require their own resolution. Record the actual clone mode and costs. The approved baseline artifact identifies the actual application and its existing startup configuration and task transport. The Worker establishes isolated network, credentials, services, mutable files, and the model gateway before normal application startup. The Workload supplies approved task inputs and checks, and the Worker assigns independently scoped per-request correlations. Core binds each step to one actual root Run using the captured request identity, execution, and source. Gaps in that identity leave the slot unknown. Preserve sequential feedback, actual business-time inputs, and fixed tool conditions within each arm. [Isolation and repair ADR](adr/0003-isolate-experiments-and-authorize-native-repair.md)

After the control no-op or Patch, check that the actual task boundary is still comparable. The `BeforeTasks` checkpoint covers the relevant state after any normal startup effects and before the first task. A state-only workload may check at a qualified backend boundary without starting the application. Each later state obligation requires its own verified writeback, completion, and state evidence.

The [Runner qualification](runner-isolation.md) exercises the ordinary application entry with separate writable copies and independent Journals. The local owner can publish the checked comparison with an explicit selection of text. Release qualification still requires measured cleanup, independent safety and performance controls.

Before dispatch, freeze the tasks, configuration, checkpoints, roles, repetitions, budget, evaluation method, acceptance thresholds, and historical permission revisions. Each `ExpectedCheck` fixes its `CheckRef`, subject selector, and any required `CheckInputDataRef`. If a selector matches several events, one data revision must apply to all of them. Otherwise require separate identifiable check boundaries. Reuse the data revision across arms and repetitions. Each actual subject needs its own `CheckInputRef` for a check with an independent reference and its own `CheckResult`.

Every required slot must resolve to a real subject in the admitted run. A blank inventory, an absent event, an incomplete capture and an unresolved judgment have different meanings. Verify the relevant coverage before relying on absence. A failed or missing normal control cannot authorize application.

For a memory repair, freeze an affected task and a normal task
before testing. The Reviewer establishes which specific wrong behavior the
affected task can reproduce. One blind review records both that behavior and
overall correctness for each answer. The state review reads each exact replaced
record and its own independent source. Core freezes the exact corrective excerpts selected independently
within the published Finding. The preservation check uses the original record
and approved normal question. A verified change notice governs the facts it
updates. The prior version supports facts that remain in force.
Bounded related passages can substantiate a conflict with an assertion in the
edited record. A scoped rejection requires a literal citation within the
approved evidence. A contextual conflict also requires a literal quote from the
edited record. An unsupported rejection leaves that copy's evidence unresolved.
Core verifies the complete inventory difference. The edited copy
must answer correctly without the targeted fault. The normal task
checks a different useful fact carried by the edited record and must pass on
both copies.

A recovery claim requires the original answer to reproduce the targeted
fault. When independent review establishes its absence on both copies, the
same comparison can verify a correction to the stored memory. That outcome
requires the original record to fail its source-backed check and the edited
record to pass. Both outcomes can qualify the same exact edit for separate
approval. Workbench identifies the scope of the evidence before application.

Core checks each real model request against the exact record and text in its
own sealed checkpoint. It compares the request with the edited text masked.
A native update can re-rank the edited record. Core accepts that movement
only when it can verify every submitted memory in the same contiguous
context block, the other memories keep their order, and the remaining
request is identical. This tests the effect of applying the native edit,
including its effect on that record's rank. A passing answer with missing
or different use evidence leaves preservation unverified. A task supported
by another record can check for spillover as a separate experiment.
[Probe design](research/repair-probe-design.md)

An observed task has its own replay eligibility. The known input must be
complete, and the owner must have sealed the native and session state
immediately before dispatch while the isolated Target accepted no other
work. Reuse the recorded application input with a fresh request ID.
Recorded model and tool results are returned only for their exact
requests under the isolated replay capability. Verify the resulting
native writeback and session alongside the actual recall and answer.
Controlled comparisons still need a valid counterfactual and the normal
task. An independently proposed question can test the behavior within
its own evidence scope.
[Original task acceptance](runner-isolation.md#replay-a-recorded-benchmark-task)

Retain each admitted comparison on the exact Finding. The first completed
comparison can request one revised edit if the original discrepancy and normal
answer are reproduced, both copies have comparable model inputs, and a required
check fails on the edited copy. A fresh Analyst receives the previous edit, the
frozen questions and only the relevant failing answers. Both questions, their
independent criteria, the cold baseline, the application image and the Reviewer
profile carry forward. An isolated execution timeout before online review can
consume one further execution with fresh copies and no new Analyst turn.
Inconclusive checks, a failed original control and incompatible recall stop
the iteration. A second blind review of an ambiguous observation can record
disagreement. A disputed judgment stays inconclusive.

### Investigate related memory

Use the Finding as the starting observation. A corrected record can be
present in an affected request while an unchanged record still contributes
to the mistake. The first failed, comparable repair can list unchanged
companion slots that both copies actually submitted. Core qualifies them
against the same cold baseline and the corresponding original writes.
Slot order, equal text alone, and semantic similarity supply no authority.
The revision reads each qualified slot or its original source only when
needed. Related slots carry no fault verdict and no permission to edit.

In an isolated diagnostic, compare the same recorded request with and
without one verified slot. Freeze question, model, time and every other
request field. Judge the specific failure on both responses and retain
uncertain or unchanged outcomes. This can establish influence for that
request. A legitimate record can influence an incorrect conclusion,
especially when the task asks for more certainty than the record supports.

The repair workflow uses one sealed set of exact changes, including sets
of size one. An independently confirmed defect and a source-grounded
replacement qualify each target. A related record can be the sole target
when the evidence supports changing it. If the Finding's record is still
wrong, its original check remains open even when a different edit fixes
the answer. Compare the approved set on fresh cold copies through native
updates. Verify each preimage, state correction, preserved fact, and the
exact remainder of the inventory. Run the same affected and normal tasks,
and check all actual requests. Use targeted diagnostics before adding
candidate combinations to avoid a search over every subset.

Apply requires one approval of the complete tested change. For the stopped
Mem0 demo, the executor verifies the staged Qdrant and SQLite state and
renews permission just before exchanging the entire state directory.
A fresh release check reads the promoted state and binds it to the frozen
tasks. An uncertain exchange keeps both generations and the intent
for reconciliation before the instance can resume.
[Repair ADR](adr/0003-isolate-experiments-and-authorize-native-repair.md)

Freeze each execution's evidence and checks by revision. Late evidence can produce a new review without changing the prior result. Runner completion, SDK evidence reception, evaluation, and authorization are separate conditions for application.

The MVP permits application to a separately authorized, quiescent demo instance. The entry point rechecks the specific immutable plan, approval, current authority, validation dependencies, and real native preconditions. Record intent before writing and distinguish actual commit from new Journal observation. Stop on partial or unknown outcome and keep reconciliation separate from retry. Apply only the original approved edit plan. On fresh evidence, assess required state and behavior separately. A successful state check can precede a still-pending behavior check. Resolve a Finding only after the required current claims pass. [Isolation and repair ADR](adr/0003-isolate-experiments-and-authorize-native-repair.md)

Replay can opt into SDK protection at the context assembly boundary. Core
projects current public Findings and clearances onto exact native versions.
A clearance requires at least one qualifying pass and a pass from every
applicable active continuous integrity and evolution approval. Integrity
applies to writes tied to an extraction. Evolution applies to writes tied to
a trusted change. Where a related task entry has yet to arrive, applicability
of evolution is unresolved and the write remains uncleared. The SDK reads
a leased index from an owner-scoped socket in the background and makes each
decision locally using the original recall proof. A current Finding takes
precedence. When a task depends on rejected or unverified recall, the SDK
ends the turn before the session or answer model starts. Tasks with
independent input can omit optional recall while preserving the original
returned slots in Journal evidence. An accepted check result reaches each
SDK on its next refresh.
Ordinary capture remains asynchronous.

A fresh recheck and any later Replay retry each use an independent clone of
the verified post-commit state, so session and native startup effects stay
in that execution. A pause for an unchecked version can link to a later
Finding only if the same native identity, lifecycle, position and content
match the original recall. [Replay operation](../benchmarks/walkthrough/README.md#protect-replies)

## Investigation scheduling and budgets

`Selected` is the default. Register checks only for explicit authorized selections or required plan slots. `Continuous` registers every matching candidate committed within the binding's effective interval. Capture the project's committed Journal boundary atomically with activation, replacement, or revocation. Route late events by commit position and retain their actual business time. Use durable progress and deduplicate by `CheckRef` and `EventRef`. Continuous admission is available only for qualified checks that can start without supplying a separate reference for every subject. Mode changes leave earlier coverage and frozen experiment obligations intact. Pending Jobs retain their check revision subject to current authorization. [Check admission](checks.md#check-approval-and-admission)

Recheck affected registered subjects when independent data, permissions, links, or coverage change. Never expand a Selected binding implicitly. Limit experiment sources to the root investigation's planned work. Use a bounded deterministic queue. Report a proven operation violation without waiting for task completion. Judge end-state obligations only at the proper checkpoint. Route unresolved semantic questions to independent evaluation. Analyst dispatch has its own operator-selected mode. Automatic dispatch requires a new actionable signal, qualified evidence, current grants, and an enforceable budget. Reuse applicable results and expose the reason when work has to wait. Measure early discovery against preregistered subsequent tasks and independent evidence. [Investigation scope and admission](adr/0009-minimize-analyst-evidence.md)

Count local work and online attempts separately. Overview exposes reported
tokens, incomplete estimates and reference cost. Settings controls models,
deadlines and the spending policy. The private worker
reserves each job or exact Finding once under the current budget lock.
A missing receipt, inactive grant or exhausted budget blocks new dispatch.

The local worker makes a sparse source-check batch eligible after three
seconds. A ready batch still waits for the online slot. The batch is
bounded by write count and by the actual encoded reviewer input. Evidence
that cannot fit intact yields an inconclusive check. A single bounded batch
can run between settled investigation turns, so a proposal, its independent
review, and its optional revision need not finish before more writes are
checked. The online slot remains serial.

The [local exercise](../benchmarks/walkthrough/README.md) allows estimated
subscription work for one explicitly selected conversation and enrolled
trigger. Starting it authorizes evidence transfer. A running call may exceed
the threshold. Production scheduling still requires enforceable limits,
appropriate account isolation, approved egress and verified cleanup.

### Analyst integration

The worker uses [Codex App Server](analyst-runtime.md#subscription-exercise)
for both roles. It opens an isolated, ephemeral Thread per turn. The
Reviewer receives bounded, typed evidence and no tools. The Analyst receives
the approved question and starting material via an exact Finding MCP grant.
The trusted host negotiates that grant and relays calls from the chosen
Thread and Turn. The Target has neither role's credentials.

A deterministic terminal check needs no Analyst. A semantic check can report
a violation independently. Investigation is a separate operation on that
Finding. Its cited hypothesis can include a replacement and must include an
affected task and an independent normal task. Reuse a representative task
from the affected behavior when its input can be replayed. The Analyst can
propose a natural question about the changed fact and a question about a
separate fact that the edit must preserve. A fresh Reviewer examines the
source, write and questions before any experiment. Both questions must be
answerable from the authorized evidence. Neither question should supply the
disputed answer or assume the event occurred. Keep the Reviewer's criteria
and hidden evaluations out of the Analyst's session. Admission binds both
questions and independent criteria to the exact proposal. A rejected task
or inconclusive comparison leaves the Finding readable.

The general read service offers authorized Finding, memory search and
historical inspection operations. The private
[investigation service](analyst-runtime.md#investigate-a-prepared-finding)
can read released results, follow individual verified relations and submit
a proposal. Its capabilities exclude approving checks, running experiments
and applying changes.

Operators choose which Memory IR evidence kinds an investigation starts with. Core selects a minimal authorized context at a fixed evidence boundary and resolves additional evidence against specific gaps. The registered check retains its own required evidence and coverage. [Evidence selection ADR](adr/0009-minimize-analyst-evidence.md)

## Workbench

The Workbench uses a fixed sidebar on desktop and a floating menu on
mobile for **Overview**, **Findings**, **Traces**, **Trigger**, and **Settings**.
Overview shows exact counts of current public findings, actionable repair offers,
and checks waiting for review. Its priority list surfaces verified model use and
current investigation or repair status. The outcome chart groups recorded public
checks into local calendar days. A selected day opens the exact check results.
Recent tasks keep their recorded outcome and link to the task trace. Findings
has a searchable inbox with states derived from recorded proposals, comparisons and
repair outcomes. Traces separates task requests and their recorded outcomes from
**Memory Activity**. The activity log shows the operation, its captured text,
and the Journal receipt time. It sizes the first page to the viewport and uses
the Journal cursor for older pages. Long previews wrap when the Inspector is
open. Snapshots remain available through evidence links and state checks.

An extraction shows the memories written by that operation. A write shows its own version and links to the extraction. Its activity row links directly to approved findings for that exact write. A published finding can pinpoint the reviewed source message. A link from a write to a shared extraction establishes which operation produced the write.

Each Finding opens with the confirmed discrepancy and a link to the approved
check. The **Evidence** view pairs the **Flagged Memory** with the supporting
source message or change notice. The supporting evidence includes the
verified previous version when the check spans versions of the same record.
A separate write associated with a cross-record change can be opened from
**Memory Trace**. While a repair is still proposed, its changes and recorded
sources appear before the trace. Published experiments show the tested repair.
The **Memory Trace** follows qualified observations at the check's boundary.
Verified use points to the actual model request at its own evidence boundary.
If investigation stops at a task check, Workbench shows the recorded stop
reason with the affected approved task from the public proposal. The private
review notes and expectations retain their review scope.

Overview groups recorded check outcomes and Codex usage by local calendar
day. Selecting a day opens a compact list of recorded checks below the chart
area. Each row opens the original decision in the Inspector. The usage chart
compares estimated Credits and reference USD. Budget enforcement uses
attributed receipts. Analyst turn duration describes provider work. The
submitted request link is available for exact reviewed versions.
The dashboard timeline compares a Finding decision with Journal receipt of
that request. Live warning lead time requires the separate trusted timing
protocol. [Timing and cost evaluation](research/memory-debugging-experiment.md#time-the-products-first-verified-warning)

A published **Repair Experiment** shows the exact memory change and both
answers to the same task where the owner shared them. Answers render Markdown
without loading remote media. Tabs switch between the affected task, normal
task, and independent checks. Each copy shows its recorded outcome. Repair
approval, a confirmed write, and independent checks of the edited state appear
as separate states. Only the separately authorized repair decision can apply
the exact edit. The latest comparison opens by default. Readers can select
an earlier result when several comparisons were published.

The Inspector opens a lineage graph with a current write in Memory Activity.
Separate connectors represent verified version changes, extraction outputs,
and model use. A dashed connection leads to snapshot or deletion evidence for
the same native record. This connection leaves native version order unknown.
For a confirmed cross-record change, a distinct connector links the earlier
record, the later change notice and the write observed in the other session.
The Finding and both capture references open directly from the relationship.
Native deletion or a repair remains a separate observed event.
The graph pages verified model requests and groups each page by session. Task
previews show the recorded question and answer when available. Use evidence
establishes model input. Demonstrating an effect on the answer requires
independent verification.

A write Finding shows the checked source and memory in a compact lineage
graph. Source links preserve the Finding's saved evidence boundary. The graph
links to a model request when that Finding has verified use evidence.
Current Findings can also open the full graph for the exact written version.

Select **Explore** to open a node's subgraph.
Extraction expands into recorded inputs and linked writes. Model use expands
into exact recall positions, submitted memory, and the recorded task result.
A recall can open its ordered candidates. Use the back control to return to
the parent graph. Each step keeps the same Inspector selection.

Event Data shows structured fields and raw payload for the selected timeline
event. A memory version opens its exact capture event. Run and check summaries
link to their underlying observations. Captured prose uses a readable text
view. The timeline distinguishes business reference time, backend times, and
Journal receipt.

Settings opens a dedicated guide until the Journal confirms contact from one registered SDK source. The startup exchange runs once in the background and confirms contact for the sources authorized by that deployment. A connection check leaves the evidence timeline untouched. The guide rereads authorized settings after updates or when the operator selects **Check SDK connection**. It opens Settings automatically on confirmation. An imported snapshot and a public storage health check establish their own separate facts.

The first-run guide separates installation, integration, and startup confirmation. It shows the current Workbench origin as an SDK configuration reference and accepts a manual connection recheck. Examples cover a supported Mem0 attachment, native OpenAI Python Chat Completions, Agents SDK task and model observation, and manual task and tool hooks. The optional reply protection example shows how to use a deployment-provided socket and handle a paused request. The examples remain available from Settings. Model and tool examples identify the actual application boundaries they observe.

Settings groups model and budget settings, SDK connection, and Diagnostics.
Each SDK source shows its connection confirmation. Capture reports are
available under the source that recorded them. A confirmed connection
establishes successful contact at least once. Diagnostics reports storage
reachability and the deployment's permission for Workbench repair approval.
The Web interface relies on Core for permitted actions and rejection reasons.

Use React, strict TypeScript, Vite, pnpm, Tailwind CSS, Radix Primitives and Colors, TanStack Router, and TanStack Query. Keep local evidence graphs bounded, with labeled edges and an accessible list. Use SVG and CSS by default. Use a single graph path. Verify focus and keyboard access, primary investigation and approval flows, and a narrow and projector-readable layout with real browser tests.

The same-origin Web session uses HttpOnly cookies with Secure under TLS and appropriate SameSite, Origin and cross-site request forgery (CSRF) checks for state changes. Treat SSE as a permission-checked invalidation signal and refetch durable state after changes or reconnect. Close subscriptions when their scope is revoked. Key in-memory query state by session, project, permission scope, evidence boundary, and resource. On logout, revocation, or deletion, cancel applicable in-flight reads and clear affected caches and selected evidence. Prevent late responses from repopulating them. Render untrusted content as text or sanitized Markdown. Keep sensitive bodies, queries, and credentials out of URLs, logs, and persistent browser caches. [Security policy](../SECURITY.md)

### Trigger

The Trigger page lists active check settings and their triggers. Operators can start from a preset and edit the question. Analyst preparation has its own trigger and starting evidence selections on the approved revision. The Finding previews the selected evidence and gaps before any model dispatch. The local Workbench session authorizes public check settings. Held evaluation uses the owner entry point. SDK capture, Analyst investigation, and native repair each use their own constrained authority.
Preset names seed new checks. Lists, filters and evidence views preserve the
operator's approved name.

| Action | Required behavior |
| --- | --- |
| Choose a trigger | Selected starts from an explicit recording. Continuous admits matching observations committed after activation. Integrity binds supplying extraction evidence. State evolution binds the trusted change entry and native version. A write can meet both conditions. Each result retains its own question and evidence. |
| Choose Analyst settings | Select the supported starting evidence and choose manual preparation or preparation after an independently confirmed issue. Related fields can be requested one at a time at the authorized cut. |
| Save or disable | Core verifies the source, settings, current authority and expected active approval. A replacement closes the previous admission interval and opens the new one at the same Journal position. Old results retain their exact approval. |
| Check a recording | Resolve the actual subject and the admitted evidence. Missing evidence stays inconclusive. A text check that needs independent judgment stays pending until review. Automatic registration conveys no approval to invoke a provider. |
| Investigate a Finding | Open the retained result and its evidence. Show the checked memory, approved explanation, exact source excerpts, and evidence gaps. Reading a result has no evaluation side effect. |

Reuse the same request identity and payload after interrupted submission. Verify stale settings, scope denial, missing evidence and retries in Workbench. [Check API](journal-contract.md#prepare-and-run-a-check)

## Access, retention, and recovery

Keep business principal, observation-source, browser, Analyst, Runner, evaluator, and repair identities distinct. Check project, scope, object, and actual parent field for each read and action. Bind content ownership and its retention to the authorized reference slot in the same transaction as the parent record. Include check definition, independent input data and bindings, historical permission records, and their source and approval materials. Approve provider egress separately. Use explicit rights for state export, check approval, and application. An Analyst hypothesis, an experiment result, and a valid content ID each carry only their own authority.

Retain immutable references to explain historical observations within policy. Report expired, redacted, missing, or deleted content distinctly. Withdraw access to affected scopes before retryable cleanup of raw, derived, cached, and artifact data. Apply deletion and revocation markers during ingest, import, and restore so old copies cannot revive access. Confirm the content owners, affected results, and recovery copies before claiming deletion completion.

Use consistent, administrator-provisioned MemScope database and artifact backups, separate from native Target baselines. Restore in isolation, verify references and permissions against current deletion and revocation records, invalidate stale execution authority, and issue a fresh restore generation for cursors and checkpoint consumers. Report recovery gaps and leave unknown Jobs held for reconciliation. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

## MVP qualification

Use independent evidence to qualify localization across memory integrity,
evolution, utilization, and cumulative behavioral drift. Preserve the
distinction between an uncaptured operation and an observed fact that lacks
an authorized query or check. Diagnose the affected boundary from the
Journal and independent checks. Verify downstream behavior and native
repair separately. [Benchmark evidence policy](benchmark-evaluation.md)

Qualify ordinary capture and native semantics, independent registered checks, authorized evidence and Analyst runtime, exact cold restore and controlled execution, and the complete Workbench workflow. Compare the same workload with no instrumentation, SDK only, SDK with background analysis, and SDK with isolated experiments. Report native behavior and resource effects separately. The additional SDK p95 latency target is the greater of 5% of baseline or 5 ms. Journal tests measure ingestion, index progress, queries, and growth at 1K, 10K, and 100K events, with the hardware and workload stated. Keep normal, non-memory, unknown, denied, stale, partially committed, and failed outcomes in the acceptance evidence. Holdout benchmark and formal labels remain independently controlled. Build the demo from a reproduced memory fault, an approved patch, native verification, and new independent observations. Report the limits of the demonstrated evidence. [Roadmap and release criteria](roadmap.md) · [Benchmark evidence policy](benchmark-evaluation.md)

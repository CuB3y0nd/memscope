# MemScope domain glossary

MemScope investigates the evolution and use of persistent agent memory. Use these terms to describe evidence, correctness, and repair.

## Systems and identities

**Target**

The agent under investigation, the native memory backends it uses, and the business state relevant to its tasks.

**Benchmark Agent**

A runnable **Target** with real memory, models, and native task entry points used to qualify capture, investigation, and repair.

**Native State**

The state the **Target** actually stores and uses, including behavior-relevant configuration, metadata, and indexes. The Target is authoritative for that state.

**Memory Journal** (Journal)

The immutable history of what MemScope captured, within the declared **Coverage** of the records it can serve.

**Observability Mode**

The Target integration in which passive capture protects the business operation if capture fails and records observable gaps. Its **Non-interference** requirement applies across tasks and background operations.

**Non-interference**

Preservation of Target call counts, arguments, results, exceptions, and state evolution during observation. Resource overhead and contention are separate measured effects.

**Evidence Source**

A registered origin of observations within a **Target** and execution scope, such as a native backend or a task execution hook.

**Producer**

The process or instance sending observations for an **Evidence Source**. Its epoch and optional sequence identify the stream used to evaluate transport coverage. Restarting a producer does not change the native memory identity.

**Backend Adapter**

The integration that relates actual native memory operations to observed identities, mutations, retrievals, and verifiable native semantics.

**Execution Hook**

A capture boundary at an existing task, model request, tool, authentication, or business-result operation.

**Run**

One actual invocation of a **Target** task, linked to the native operations and model requests attributed to it.

**Task Scope**

An application's observed task entry and terminal boundary, with the context that associates its operations with one **Run**.

**Invocation**

An individual model call observed during a **Run**. A run can contain multiple invocations with independent request evidence.

**Session**

A Target conversation or interaction state in its native scope. Multiple **Runs** can belong to it.

**Execution**

One actual isolated attempt at an **Experiment Arm**. Its workloads, state, and evidence belong to their own execution scope.

**Kernel**

The MemScope operations for authorized evidence queries, checks, investigation, and experiment admission.

## Memory and its use

**Memory Key**

The registered backend **Evidence Source**, the native key in its actual structure, and a generation when native ID reuse is confirmed. An unresolved generation leaves identity continuity unknown.

**Memory Version**

An immutable observation of memory at a particular point in its **Memory Key** lifecycle. Distinct versions can have identical content.

**MemoryRef**

An immutable reference to one **Memory Version**, pairing the **Memory Key** with its observed version identity.

**Observed Head**

The latest native state that the **Memory Journal** can support for a **Memory Key**. Its state is Known, Deleted, or Unknown.

**Memory Observation**

Content or metadata captured at an actual operation, with native identity and version only as far as the evidence establishes them.

**Operation**

A captured call or action at a **Target** boundary, with the available inputs, result, or failure.

**Mutation**

A confirmed native memory change, including creation, update, or removal. The available before and after evidence can have different **Coverage**.

**Version Transition**

A verified direct succession between two **Memory Versions** of the same **Memory Key**.

**Memory Derivation**

A verified information relationship from a particular origin to a resulting **Memory Version**. A version can use more than one origin.

**Native Revision**

A backend's version evidence for one record within a registered storage lifetime. A qualified comparison between a completion receipt and a returned revision can identify the observed write a search returned. Journal arrival order, a native identifier and equal text alone cannot identify that write.

**Recall Hit**

One item in an actual native retrieval response, at its original position. Two identical items occupy separate positions. Each can independently have a verified **Native Revision** or an unresolved version.

**Context Use**

A recorded client-visible model request and its actual memory-derived fragments, with any verified **Context Origins**. Its scope is the observed request boundary.

**Context Origin**

The verified source of an injected fragment, expressed through a **Recall Hit**, a **MemoryRef**, or both.

**Task Result**

The observed terminal **Target** outcome and captured output or business evidence from the application's own termination boundary. A terminal observation can leave asynchronous native changes and their capture pending. A **Check Result** records the independent assessment.

## Evidence and diagnosis

**Memory IR**

The common representation of actual memory operations and the identity, context, and task evidence needed to interpret them.

**Observed Fact**

A claim about an actual occurrence supported by evidence from the relevant operation boundary.

**EvidenceRef**

A typed, immutable reference to a particular item of evidence. Current authorization and availability govern resolution.

**Captured Content**

The material recorded for an observed field and its capture state. States are Available, Redacted, Truncated, Not Captured, and Unavailable.

**Coverage**

The availability of evidence for a declared source, run, time range, category, or field. States are Complete, Pending, Partial, Unknown, and Unavailable. Complete requires verification within the given capture contract and boundary.

**Knowledge Boundary**

The committed **Memory Journal** position that bounds the observations available to a query or check. A reproducible check also fixes the independent input and permission revisions available at evaluation.

**Projection Boundary**

The processed Journal prefix and applicable reference resolution revision for a derived evidence index. A fixed **Knowledge Boundary** can have different verified links after a late reference resolves.

**Native Record Time**

A creation, modification, or expiry time reported by the memory backend for the observed record.

**Business Time**

The evidenced reference time actually used in an application operation. Preserve the original precision of a calendar date or an instant, along with any explicitly known timezone.

**Effective Time**

The time or interval for which an independent fact, rule, or grant applies.

**Source Session Time**

The original recorded time of a session, which can provide a historical context for its messages during replay.

**Current Applicability**

Whether a historical **Check Result** or **Experiment Result** still supports a claim under the current configuration, evidence, and applicable requirements.

**Verifiability**

Whether the evidence supporting a result is still available for an authorized investigation.

**Check Question**

The approved question for an independent judgment. Changing the question creates a new **Check Approval**. A preset supplies an initial question. An investigation can pursue a different hypothesis without changing the check.

**Evidence Profile**

The verified relationships, evidence and **Coverage** needed to assess a particular question about a **Check Subject**. A profile can establish which conversation reached an extraction while leaving the meaning of a statement open.

**Check Preset**

A starting question and supported **Evidence Profile** for a registered check. An operator can change the question and trigger while Core continues to qualify the actual evidence.

**Check Approval**

An approved question, **Evidence Profile**, source and trigger. A `CheckRef` identifies the immutable approval revision used by a check.

**Check Subject**

The actual event identified by an `EventRef` for a check. A **State Snapshot** uses the anchor event of the registered manifest across all batches.

**Selected**

The default **Check Approval** mode. Only explicitly authorized selections and planned verification slots register checks. An unselected event has no outcome.

**Continuous**

The **Check Approval** mode that registers every matching event committed within the approved scope after activation and through the end of that revision. Registration can precede evaluation. A check with an independent reference needs a qualified path for supplying independent input to future subjects.

**Independent Fact**

A fact with verified provenance, scope, and applicable time, established independently of the **Target** behavior or **Analyst** claim under evaluation.

**Check Input Data**

The approved, named string collection for an independent check, with its independent sources and approval. A `CheckInputDataRef` identifies immutable data. Planned work freezes it before execution. A manual historical check can approve it immediately before registration.

**Check Input**

The verified association of one **Check Input Data** revision with an approved `CheckRef` and actual `EventRef`. A `CheckInputRef` identifies this association and its revision. Missing input leaves the value unknown. An explicitly approved empty reference has a separate meaning.

**Historical Read Permission**

An independently approved decision to allow or deny a business principal's read of a specific **Memory Key** during a stated validity interval. Current access to evidence in MemScope requires separate authorization.

**State Snapshot**

An immutable manifest describing observed native state in a registered scope at a verified consistency boundary. It describes state for evidence and is distinct from a **Baseline Artifact**.

**Independent Evaluation**

An assessment using separately held criteria, fixed evidence, a recorded method and version, and expressed uncertainty. The evaluator is independent of the **Analyst**.

**Check Result**

A revision of the assessment for one **Check Approval** and **Check Subject**, with its actual inputs, evidence, and **Coverage**. Its outcome is `Satisfied`, `Violated`, `Inconclusive`, or `NotApplicable`. `Pending` describes unfinished work.

**Memory Assessment**

A derived statement about how particular **Check Results** apply to specific memory evidence at a declared **Knowledge Boundary** and **Effective Time**. The **Observed Head** describes native state separately.

**Analyst**

An investigator working on one authorized **Finding** revision. The Analyst can
request evidence, propose a hypothesis, suggest two tasks and offer a candidate edit.

**Reviewer**

An independent evaluator with a fixed question and approved evidence. A
review of proposed tasks tests neutrality, answerability and whether the
second task independently checks behavior that should be preserved.

**Investigation Context**

The question, coverage gaps, and authorized **EvidenceRefs** and excerpts
provided to the **Analyst** for one investigation at its **Knowledge Boundary**.

**Diagnostic Claim**

One assessable statement in a **Finding**, with evidence and a distinct assessment of Suspected, Supported, Contradicted, or Inconclusive.

**Finding**

A revisioned record of a public check violation on an observed subject.
A **Finding** can remain visible when investigation stops or a comparison
fails. Whether it affected an answer requires separate evidence.

The Memory Integrity preset can publish several concerns about how a write
represents one user message. Each has an excerpt from the memory and input.
A concern that needs evidence names what remains unknown. One proposed patch
may combine exact, non-overlapping edits to that version. Independent
verification tests each included concern and runs a separate normal task
before offering approval.

## Experiments and repairs

**Baseline Artifact**

An approved immutable copy of the complete native state and dependencies, with the identity and qualified startup conditions of the existing application.

**Experiment**

A frozen plan and the resulting isolated **Executions**. It defines the **Baseline Artifact**, workloads, intervention, evaluation slots, and budget.

**Experiment Arm**

One intervention condition for a declared **Workload**, such as the native state control or Patch treatment. Repetitions have independent **Executions**.

**Workload**

An ordered sequence of approved task inputs and required check slots. A multi-task workload preserves the **Target** state produced by earlier tasks in its own **Experiment Arm**.

**Sandbox**

A separately qualified computing environment for untrusted tool programs, scoped to the particular call and isolated from application state.

**Verification Slot**

An approved check revision, subject selector, checkpoint, role, and any required **Check Input Data** revision for assessing native state, task behavior, or safety within an **Experiment**. Each execution must establish its own actual subjects.

**Experiment Result**

A record of actual **Executions**, their evidence and coverage, and independent **Check Results** under the tested conditions.

**Candidate Patch**

An immutable proposal for exact native memory changes, tied to a **Finding** revision, authorized scope, native preconditions, and supporting evidence.

**Patch Application**

An independently authorized attempt to perform the verified **Candidate Patch** on the approved quiescent demo Target. Its native commit and capture are separate observations.

**Post-application Check**

A new **Check Result** on observed state or later actual behavior after **Patch Application**.

## Workbench

**Overview**

The Workbench home. It summarizes flagged observations and recent tasks.
**Findings** opens each result, its investigation and any published comparison.
**Traces** provides task timelines, memory activity and search.

**Inspector**

The shared view that resolves an authorized exact reference and shows its supported evidence, scope, and coverage.

**Setup**

The Workbench page for SDK connection, capture coverage, unresolved work, metered usage, review limits and runtime diagnostics.

**Trigger**

The Workbench page where the operator chooses the check, qualifying
events, investigation conditions and initially available evidence.

**REPLAY**

The local application transcript. It displays recorded benchmark turns or
live application replies. Workbench owns investigation, evidence and repair.

## Benchmark evaluation

**Benchmark**

A published or frozen source of tasks and independent evaluation criteria. Original histories supply allowed tasks and historical traces can supply recorded evidence.

**Benchmark Replay**

An actual execution of an allowed history prefix and task on the **Benchmark Agent**.

**Memory Failure**

An independently supported fault in memory integrity, evolution, use, or cumulative behavior arising through memory feedback.

**Memory Debugging Case Suite**

Development and evaluation records that bind source case identifiers to real
executions, independent outcomes, and supported causes. Related questions
and reruns from the same original history or feedback trajectory share one
group, including known reuse across benchmarks.

**Fault Localization Set**

Original executions with verified faults and acceptable observable causes for localization evaluation.

**Detection and Repair Set**

Prospectively frozen scenarios that measure discovery, false positives, verified repair, and normal behavior. It retains normal, non-memory, unknown, and incomplete outcomes.

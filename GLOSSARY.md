# MemScope domain glossary

MemScope investigates the evolution and use of persistent memory in a real agent. This glossary defines the language used to describe observations, assess behavior, and verify repairs.

## Language

### Systems and identities

**Target**

The agent under investigation and the native memory backends it uses.

**Reference Target**

A runnable question-answering **Target** used to verify capture, investigation, and repair with original **Benchmark** histories, a real memory backend, and an answering model.

**Native State**

The state the **Target** actually stores and uses, including behavior-relevant metadata, indexes, and configuration. The **Target** is authoritative for its current native state.

**Memory Journal** (Journal)

The authoritative history of what MemScope captured from a **Target**. Its entries describe **Native State** and its use within the limits of their **Coverage**.

**Non-interference**

The requirement to preserve the **Target**'s native call counts, arguments, results, exceptions, and state changes during observation. Its resource dimension concerns the overhead and contention that observation and experiment workloads introduce.

**Evidence Source**

A registered origin of observations within a **Target**, such as a native memory backend or a task execution hook. Several sending processes can report for one source.

**Run**

One observed invocation of a **Target** task. It can contain several native operations and model invocations and can be associated with a **Session**.

**Session**

A **Target** conversation or interaction state in its native identity scope. Several **Runs** can share one session.

**Execution**

One actual isolated run of an **Experiment Arm**. Each repetition and retry attempt has its own execution identity and **Evidence Sources**.

### Memory and its use

**Memory Key**

The identity of one logical memory within a native backend **Evidence Source** and its observed record lifecycle.

**Memory Version**

An immutable observation of a memory at a particular point in its **Memory Key** lifecycle. Versions can contain identical content and still represent distinct observations.

**MemoryRef**

An immutable reference to a **Memory Version**, pairing its **Memory Key** with its observed version identity.

**Observed Head**

The latest state that the **Memory Journal** can establish for a **Memory Key**. It can point to a **Memory Version**, record a confirmed deletion, or be unknown when evidence is insufficient.

**Memory Observation**

Memory content or metadata captured at an actual operation, with an identity or version when the evidence establishes one. A **Recall Hit** can contain a memory observation whose version is unknown.

**Operation**

An observed call at a **Target** boundary with its available inputs, outcome, and returned evidence. A separate **Mutation** establishes a confirmed memory change associated with that call.

**Mutation**

A change to native memory whose commit is confirmed. The affected identities and the before and after states can have different levels of **Coverage**.

**Version Transition**

An observed direct succession between two **Memory Versions** of the same **Memory Key**. The relation establishes state continuity.

**Memory Derivation**

A captured relationship between a particular input and a resulting **Memory Version** that used that input. One derived version can have multiple sources.

**Recall Hit**

One item in the actual return list of a native retrieval operation, identified by its original position. A **Context Origin** can link a hit to an injected fragment.

**Context Use**

The memory-derived fragments actually included in a client-visible model request, with **Context Origins** where the mappings were captured. This evidence establishes what the client submitted for that invocation.

**Context Origin**

A verified source of an injected fragment, identified by a **Recall Hit**, a **MemoryRef**, or both. A fragment can summarize several verified origins.

**Task Output**

A response observed at a **Target** boundary, in that Target's own fields. A registered checker can use it alongside independent facts to assess the task outcome in a **Check Result**.

### Evidence and diagnosis

**Memory IR**

The common representation of memory observations and the task, identity, context, and outcome evidence needed to interpret them.

**Observed Fact**

A statement about what actually occurred which is backed by captured evidence at the relevant operation boundary, such as a retrieval return, application decision, or confirmed **Mutation**.

**EvidenceRef**

A typed, immutable reference to a specific observation, version, content object, rule, check, experiment input revision, execution, or evidence slot. Its current availability and authorization are evaluated when it is read.

**Captured Content**

The material recorded for an observed field, with its state at capture identified as Available, Redacted, Truncated, Not Captured, or Unavailable.

**Coverage**

The evidence available within a declared scope, such as a source, run, time range, event category, or field. Its states are Complete, Pending, Partial, Unknown, and Unavailable, with Complete requiring a verified capture contract for that scope.

**Knowledge Boundary**

The committed **Memory Journal** position that bounds what could be known from the Journal when evaluating a subject. Native occurrence time and business fact effective time describe separate aspects of the same investigation.

**Native Record Time**

A creation or modification time reported by a memory backend for a particular native record. An observed version preserves the time reported at its observation boundary.

**Effective Time**

The time or interval for which a business fact or rule applies under an independent **Memory Specification**.

**Source Session Time**

The time the source records for an original conversation session. During historical replay it can anchor relative expressions in that session.

**Current Applicability**

Whether a historical **Check Result** or **Experiment Result** still supports a claim about a current state, given the applicable rules, configuration, and other dependencies.

**Verifiability**

Whether the supporting evidence for a historical result can still be inspected. Changes to permissions, retention, or content availability can affect verifiability.

**Memory Specification**

The authorized and versioned facts, rules, or assertions that define correctness for a scope and effective time. Sources include authoritative business records, grants, or independently confirmed benchmark assertions.

**Registered Checker**

An approved evaluator with a declared subject, required evidence, and coverage. It applies a rule and its independent inputs under the applicable **Memory Specification**.

**Benchmark**

A published or frozen collection of tasks and independent evaluation criteria. Original histories can supply workloads. Existing traces can supply evidence about the executions that produced them.

**Benchmark Replay**

An actual execution of a **Benchmark** task and its permitted history prefix on the **Reference Target**. Its evidence describes that execution within its **Coverage**.

**Memory Failure**

An independently confirmed violation of expected memory integrity, state evolution, utilization, or behavior across successive feedback and memory changes. A run can contain several faults and can have a correct task answer.

**Memory Debugging Case Suite**

The development and evaluation index that binds allowed source cases to actual executions, independent outcomes, and evidence-backed fault annotations. It uses a **Fault Localization Set** of known faults and a **Detection & Repair Set** of prospectively frozen scenarios.

**Fault Localization Set**

Original recorded executions with independently known faults. Acceptable observable causes determine which faults can be scored for localization.

**Detection & Repair Set**

Prospectively frozen scenarios for evaluating discovery, false positives, repair, and preservation of normal behavior. Retains normal and non-memory controls, unknown outcomes, and incomplete executions.

**Independent Evaluation**

An assessment made using separately held criteria, with its method, version, evidence, and uncertainty recorded. A registered deterministic assertion can produce a **Check Result** when its required evidence permits a decision.

**Check Result**

An independent evaluation of a subject against an applicable rule in a **Memory Specification**, with fixed evidence and **Coverage**. The outcome is Satisfied, Violated, Inconclusive, or Not Applicable.

**Analyst**

An AI investigator that uses authorized evidence to propose hypotheses, experiments, and candidate repairs.

**Analyst Hypothesis**

A possible explanation or expected effect proposed by the **Analyst**, supported by cited evidence to the extent that it is available. An independent **Check Result** can evaluate a testable part of the hypothesis.

**Diagnostic Claim**

One assessable statement in a **Finding**, with its own evidence and assessment. A claim can be Suspected, Supported, Contradicted, or Inconclusive.

**Finding**

A revisioned investigation record that groups related **Diagnostic Claims** about a subject. Its lifecycle is Open, Resolved, or Dismissed.

### Experiments and repairs

**Baseline Artifact**

An approved, immutable set of inputs for an isolated **Experiment**, with a manifest of its dependencies, source identities, configuration, and **Coverage**. A full Target baseline includes the native memory and business state needed by the registered tasks.

**Experiment**

A frozen plan and its isolated **Executions**, with an approved **Baseline Artifact**, defined arms, an evaluation, and a budget. A counterfactual comparison includes the same task and baseline in an arm without intervention.

**Experiment Arm**

One task and intervention condition within an **Experiment**. Several independent **Executions** can test the same arm.

**Experiment Result**

The record of the actual isolated **Executions**, their fixed evidence and **Coverage**, and the independent **Check Results** that evaluate them. The result supports conclusions within its tested conditions.

**Candidate Patch**

An immutable proposed repair tied to a **Finding** revision, the expected memory or configuration state, and supporting evidence. Validation and authorized application are separate actions.

**Patch Application**

A separately authorized attempt to carry out a validated **Candidate Patch** against a specific **Target** after checking its native preconditions. Its outcome is Not Executed, Confirmed Committed, Confirmed Uncommitted, Partially Committed, or Unknown.

**Post-application Check**

A **Check Result** on newly observed **Native State** or behavior after a **Patch Application**. It assesses whether the original risk is resolved under the currently applicable **Memory Specification**.

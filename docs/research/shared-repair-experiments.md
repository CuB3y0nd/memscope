# When can Findings share a repair experiment?

One committed write can misstate its source and erase an earlier fact that
should survive. Keep both Findings. When one exact replacement can address
both and the same approved workload can test both, run one control and one
treatment. Bind each Finding's required checks to the actual evidence from
those executions. Share the execution cost and preserve each Finding's own
decision. [Memory problem families](../architecture.md#diagnose-with-independent-evidence)

## Share one planned comparison

Core can already list current public Findings for an exact `EventRef`.
Use the origin Journal and that write as the lookup key. Record similarity,
the same native ID on a later write, and a shared recall hit are insufficient
for grouping. The current comparison, private task review, and publication
bind to a single exact Finding revision. Keep those boundaries and add an
explicit, bounded list of participating Finding revisions and required slots
to one admitted comparison. The association is for planning work. Each
Finding keeps its subject, authority, and historical evidence cut.
[Finding lookup](../../crates/memscope-core/src/findings.rs) ·
[Experiment types](../../crates/memscope-core/src/experiments/types.rs) ·
[Task review](../../crates/memscope-core/src/experiments/trial.rs)

1. Before dispatch, approve the exact native replacement, each Finding's
   applicability, and the ordered workload. Freeze each check revision,
   checkpoint, subject selector, role, and independent input and permission
   revision. The first slice can keep the Runner's existing affected task
   and same-record normal task. A single response can supply evidence for
   two independent criteria when the approved question asks for both.
   Preserve the independent review of task wording and expected results.
   [Isolation and repair ADR](../adr/0003-isolate-experiments-and-authorize-native-repair.md)
2. In the Runner, start the two arms on independent writable copies of one
   verified cold baseline. Reserve one execution per arm and repetition
   under the admitted plan. Coalesce exact duplicate requests within the
   authorized plan before dispatch. Keep separate execution identities for
   fresh repetitions and eligible retries. Keep each retry's evidence and
   outcome. Check actual native effects, captured task identity, model
   inputs and comparable context before treating recovery as causal.
   [Repair validation](../architecture.md#validate-and-apply-a-repair)
3. In Core, resolve each slot to its own actual subject and immutable check
   result. Multiple slots can refer to the same observed request, response,
   or state checkpoint through independently authorized bindings. A stored
   result carries over only for the same approved check, subject, evidence
   cut, applicable inputs and permissions, and method. Publish only the
   applicable approved summary on each exact Finding. Check permissions on
   read and keep arm evidence and held criteria in their owning scopes. A
   later Finding or changed requirement needs its own assessment. A
   retrospective check can inform diagnosis, while a repair offer requires
   slots approved before dispatch.
   [Check model](../architecture.md#diagnose-with-independent-evidence) ·
   [Comparison read and approval](../journal-contract.md#journal-api)

Match the frozen execution inputs exactly. Include the
native baseline and scope, application image and configuration, initial
session state, complete ordered task frames, business time, recall and
writeback policy, model and tool dependencies, and the arm's exact native
edit or no-op. Include the repetition and execution limits in the admitted
plan. Preserve generated request IDs as evidence of the actual runs. A
change to task wording, task order, preceding writeback, or effective time
can require a new run even with the same write and patch. Keep the sharing
inside one admitted comparison. Bazel's action cache illustrates the value
of declaring inputs and environment before reuse. Live model replies
require their own evidence of repeatability.
[Bazel remote caching](https://bazel.build/remote/caching#overview) ·
[Workload definition](../../GLOSSARY.md#experiments-and-repairs)

## When candidate patches differ

Use sibling Findings to get one reviewed candidate that covers all
participating requirements where possible. If distinct edits genuinely
need testing, a later extension could freeze them with the same workload
before any result, run one unedited arm per repetition, and give each edit
its own independent restore. Shared control observations count once. A
retry after changing the workload, a revised patch proposed after seeing
results, or a changed dependency needs its own prospective comparison under
the current paired contract. A missing or invalid common control leaves
every dependent contrast inconclusive. For stochastic workloads, predeclare
repetitions and analyze the contrasts as sharing observations. Dunnett's
common-control work addresses joint inference under its statistical
assumptions. FDA's clinical trial guidance describes the use of a common
control for simultaneous tests and the need to revise it when the standard
of care changes. The equivalent risk here is a control run under different
application or provider conditions.
[Dunnett, *New Tables for Multiple Comparisons with a Control*](https://sciences.ucf.edu/biology/pascencio/wp-content/uploads/sites/24/2016/11/Dunnetts-table.pdf#page=2) ·
[FDA, *Master Protocols*, § V](https://www.fda.gov/media/120721/download#page=10)

### Where current executions repeat work

Two existing Cedar repair attempts used the same control checkpoint,
ordered task frames apart from occurrence identifiers, and review
requirements. Their treatment checkpoints differed. The Runner restored
and executed both controls. Each called the embedding model twice and
the answer model twice. The controls took 10.47 and 10.39 seconds on that
machine. These are recorded durations of separate controls. The second
candidate also followed a previous comparison, so the record cannot
qualify retrospective control reuse. It identifies work a prospectively
approved shared control could avoid under equivalent conditions.

The local study identifier is `walkthrough-s2bqfhv6`. The SHA-256 values
of the two `control/execution.json` records are
`e9ba47ab28888aac7129649c4ba13a3b8301a27722fdcc02c48ddd0f27e34d71` and
`804a7238ad94aa2588302794f0dd7ac8382626e2f63044ad513e4e7396f01edd`.

For an illustrative dispatch case, the write incorrectly says an order can
ship without signed release and drops its previously approved quantity. It
still gives the correct destination. Freeze the affected question about
release and quantity, and a separate normal question about destination.
One candidate fixes the release rule. Another also restores the quantity.
Only the second qualifies for the combined offer if both affected criteria
fail on the control and pass after the edit, the destination probe passes
in both arms under comparable use, and the exact native edit is verified.
If quantity remains inconclusive or a known preservation obligation fails,
withhold the combined offer. The source has to establish both proposed
changes independently. [Repair probe design](repair-probe-design.md)

Offer one exact verified replacement for one separately registered, stopped
demo. Each authorized view of the comparison refers to that same decision.
If several replacements pass every required check, prefer the smallest
source-supported semantic change. The owner authorizes the exact comparison
and edit and the executor claims that permit once. A competing edit based
on the old version needs a fresh baseline after any commit. Recheck the
actual native precondition before writing. Resolve each Finding only when
its own required fresh checks pass after application.
[Demo application and fresh verification](../runner-isolation.md#approve-a-verified-change-for-a-stopped-demo)

Keep semantic review quality in the acceptance criteria. A MemScope source
review pilot cut input tokens with a batched prompt and missed the known
distortion. Share verified observations and resolve structured predicates in
Core. Keep independent semantic criteria intact. Provider prompt caching can
discount repeated prefix processing on a new model request. A new response
is still generated. Count cache discounts in measured usage where available.
[Source review pilot](source-review-cost.md) ·
[OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching#frequently-asked-questions)

## Smallest useful acceptance exercise

Use a held dispatch case with independently confirmed integrity and evolution
Findings on the same exact Mem0 write. Compare separate per-Finding plans
with one paired comparison covering the same tasks and criteria. Keep model,
settings, budget, deadlines, and qualification conditions fixed. Run a
deterministic fixture for exact scheduling counts and a bounded native
replay through the ordinary Benchmark Agent for evidence and application.
Hold a new case and negative controls for prospective evaluation.
[Benchmark evaluation policy](../benchmark-evaluation.md#freeze-and-evaluate-two-sets)

- For two compatible Findings on one patch, expect four planned arm
  executions under separate pairs and two under the shared plan, per
  repetition and before retries. If a later design admits three distinct
  candidates with a common control, expect six versus four. These are
  execution counts for the specified workloads.
- Require the same independently correct verdict for every required slot.
  The shared decision should match the conjunction of the separate
  comparisons' required results. Exercise a different write with the same
  native ID, a task or cutoff changed after admission, incompatible
  permission scopes, and missing normal or capture evidence. Verify that
  ineligible cases yield no shared approval or evidence exposure. A
  concurrent duplicate submission should reserve the arms only once.
- In the native exercise, verify one authorized native commit, rejection of
  stale preconditions, and independent fresh decisions for both Findings.
  Compare restores, task and provider calls, tokens or estimated Credits,
  Analyst and Reviewer attempts, elapsed time, and inconclusive outcomes at
  matched coverage. Include failed attempts and retries. Report cost per
  verified repair and distinct Findings covered. Measure runtime and
  Credits separately from the planned execution count.

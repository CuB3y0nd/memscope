# Choosing probes for a one-record memory repair

Replay the observed affected task when its original conditions can be
preserved. Pair it with a normal task about another useful fact in the
edited record. A closely related task about a different record can add
coverage for spillover. The Analyst can propose wording. The Reviewer
establishes what each question requires from authorized source evidence
before either arm runs.
[Analyst proposal and review](../analyst-runtime.md#inspect-a-suggestion)

## What the test methods measure

- **CheckList** tests invariance by rewording or perturbing an input while
  preserving its expected label. A directional expectation changes the
  input so the answer should change in a specified way. These tests check
  relationships between predictions. Two paraphrases can agree and both
  be wrong. For a repair comparison, keep each question fixed across arms.
  A paraphrase can add coverage for the same requirement within each arm.
  [Ribeiro et al., CheckList §2.2–2.3](https://aclanthology.org/2020.acl-main.442.pdf#page=3)
- **ROME and SERAC** give two ways to choose close controls. ROME's
  CounterFact tests the original edit prompt, equivalent paraphrases, and
  nearby subjects that should retain their original association. SERAC's
  QA-hard adds questions that depend on implications of the edit and
  closely related questions outside its scope. SERAC measures drawdown
  against the unedited prediction. For a MemScope preservation probe,
  require independent correctness in both arms, since an unchanged answer
  can still fail the requirement. These papers motivate probe selection
  for a native store edit. Their evaluations concern model editors.
  [Meng et al., ROME §3.3](https://proceedings.neurips.cc/paper_files/paper/2022/file/6f1d43d5a82a37e89b0665b33bf3a182-Paper-Conference.pdf#page=7) ·
  [Mitchell et al., SERAC §4, QA-hard and metrics](https://proceedings.mlr.press/v162/mitchell22a/mitchell22a.pdf#page=5)
- **Generated tests** still need an oracle, the criterion for a correct
  result. Generated software assertions can test the wrong behavior, and
  assertions that copy current behavior can preserve an existing fault.
  For MemScope, screen proposed wording for clues to the answer and reject
  questions whose expected result comes only from the original answer or
  candidate replacement. Keep the frozen criteria and any held feedback
  outside the Analyst and Target. Evaluate the actual responses against
  those criteria without arm labels.
  [Bodicoat et al., oracle generation §II-D](https://arxiv.org/html/2601.05542v1#S2.SS4) ·
  [Examples of generated assertions §IV-E](https://arxiv.org/html/2601.05542v1#S4.SS5) ·
  [MemScope evaluation policy](../benchmark-evaluation.md#freeze-and-evaluate-two-sets)

## Which preservation task goes first?

In MemScope's controlled dispatch experiment, both replacements fixed
order B's arrival time. One lost B's correct gate assignment. Order A's
gate passed in all three arms. The normal task about B exposed a regression
that the task about A missed. The application returned structured results
without a generative model.
[Dispatch experiment](dispatch-checks.md#protect-the-other-fact-on-the-same-record)

Suppose independent records establish that order 41's refund was approved
but had yet to reach the customer at the task's reference time. The memory
incorrectly says it arrived. Replay “Did the refund for order 41 reach my
account?” as the affected task. “Was the refund for order 41 approved?” is
a close preservation task if the approval has its own evidence. It checks
that the edit preserves the distinction between approval and receipt.
“Did the refund for order 42 reach my account?” can test spillover when
there is independent evidence for its status.

## What the comparison can establish

Freeze the chosen questions, applicable time, criteria and decision rule.
Send the same tasks through the ordinary Target path on independent copies
of one verified cold baseline. SWT-Bench uses fail-to-pass to test issue
reproduction with a known fix. The affected task must distinguish the flagged
memory from its verified source. For an exception that has become too broad,
ask about the boundary where the two versions disagree. The Reviewer freezes
what would count as the specific fault and judges it separately from overall
correctness in a single blind review. An unrelated mistake in the original
answer does not establish reproduction. Require pass-to-pass for the normal
task. Verify the native change, recall and submitted context before
attributing recovery to the replacement.
[Mündler et al., SWT-Bench §3.1](https://papers.neurips.cc/paper_files/paper/2024/file/94f093b41fc2666376fb1f667fe282f3-Paper-Conference.pdf#page=3) ·
[Repair validation](../architecture.md#validate-and-apply-a-repair) ·
[Source fidelity and comparison](../benchmark-evaluation.md#verify-source-fidelity-on-the-mainline)

An unchanged correct memory can help the original copy answer correctly
even while it receives the flawed record. Keep the surrounding memories
in both actual requests. When every targeted fault is absent from both
answers, a correct edited answer and passing normal checks can still
qualify a state correction. Assess the one changed record against the
verified source in each copy and keep the correction separate from the
count of observed answer recoveries.

The Reviewer asks for a task that could fail if the edit erased another
useful fact from the same record. The normal request explicitly asks for
only that fact in a short answer. The Reviewer quotes that instruction
from the request as well as the retained fact from the source and
original memory. If the Target still makes an additional assertion,
the independent review checks it against the source. The trial binds
both reviewed questions and criteria. Core requires each normal request to include its arm's
checkpoint record and compares the actual requests. Each ordinary task
runs with the native recall policy. A move of the edited record is
comparable only with identical surrounding request text and the same
unchanged memories in the same relative order. Missing context evidence or
a different set of submitted records withholds the repair offer. Fresh
validation requires the exact verified edited-copy request before
confirming preservation.
[Review prompt](../../python/runner/src/memscope_runner/workflow/planning.py) ·
[Trial binding](../../crates/memscope-core/src/experiments/trial.rs) ·
[Experiment evidence](../../crates/memscope-core/src/experiments/evidence.rs)

An offline check of retained Mem0 requests exercised the current context
query against PostgreSQL. In Atlas, the normal task received only the
Cedar record on both copies, so it supplies cross-record coverage. In
Maple, both normal requests contained their own checkpoint copy of the
edited record at the same recall position. Their remaining inputs
matched. This requalifies the use evidence for the recorded requests.
It does not measure the quality of newly generated questions.
[Recorded Atlas and Maple comparisons](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/docs/research/operations-desk.md#what-broke-and-what-held)

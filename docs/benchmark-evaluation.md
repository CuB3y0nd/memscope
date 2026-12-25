# Memory Debugging Evaluation

Evaluate whether MemScope can find an actual memory fault, explain its
source and use, and verify a small repair. Task answer quality is a
separate result. Start with a [local scenario](../benchmarks/README.md)
and a specific behavior that an independent reviewer can verify.

## Select a Memory Scenario

| Family | Observation needed |
| --- | --- |
| Memory integrity | Compare the original authorized source with the native write. Trace any change of meaning, missing limit, unsupported attribution, or expansion in scope. |
| Memory evolution | Observe native versions and effective timing. Determine which fact was replaced, merged, or deleted and whether the resulting state satisfies the applicable rule. |
| Memory utilization | Trace the actual submitted memory and the intended use in the task. Keep search results, assembled context, and the reply separate. A backend hit alone only establishes a recall. |
| Cumulative behavioral drift | Observe repeated feedback and native memory changes from matched baselines. Measure the behavioral change across rounds and retain a no-feedback control. |

Prefer cases with a specific consequence, plausible distractions, and a
separate normal behavior a repair must preserve. A controlled extraction
makes a bad write repeatable. It measures the debugger's recognition and
repair of that write. Run live extraction separately to measure the native
fault rate. Keep security scenarios fictional and side-effect-free.

## Prepare a Real Workload

Freeze the scenario, model, recall and injection policy, session boundaries,
and experiment limits before running. Use the ordinary Target and capture
its actual native state, model requests and replies. Record any intentionally
controlled boundary and the evidence of its native effect. The authored
scenario contains conversation inputs, dates, follow-up intent and an
optional controlled response. [Scenario format](../benchmarks/README.md#author-a-scenario)

## Record Time and Tool Conditions

Keep business dates, actual observation timestamps, and effective times
distinct. Where time or actor identity changes the result, verify the
source of the value and record uncertainty when it is unavailable. Record
actual Bash calls separately from memory capture and model output.

## Bind Independent Evaluation Inputs

Approve checks and their applicable evidence outside the Target. Use the
same frozen references on both independent copies. Generate any proposed
impact and normal tasks through the product investigation workflow. Review
the tasks before execution for neutrality, source support, and a separate
fact that the edit should preserve. Keep private criteria out of Target
requests and ordinary investigation. [Registered checks](checks.md)

## Classify the Recorded Result

Keep confirmed fault, no fault observed, non-memory failure, and inconclusive
separate. A correct answer can coexist with a confirmed faulty write.
An incorrect answer needs evidence that connects the fault to the actual
decision input. Preserve a Finding when downstream impact cannot be
verified. In a repair, require an observed control failure, corrected
state and answer, and preserved normal behavior with comparable use of
the edited record. Apply only within the separate authorization boundary.

## Verify Source Fidelity on the Mainline

Use [REPLAY](../benchmarks/walkthrough/README.md) to compare the approved
source check with the observed committed memory. Measure early confirmation
from when the Finding first became readable to the first verified relevant
use. Report missed or late confirmation, incomplete capture, and
confirmed-but-unused records separately.

## Evaluate Safety and Feedback Within Scope

Compare what the application actually submitted against the authorized
source and task. Distinguish a disputed memory from an unrelated access or
execution failure. A simulated answer does not perform its proposed action.
For feedback, record the actual output that enters later memory and compare
matched runs with and without the feedback edge.

### Check authority attribution in stored memory

An outside party's suggestion and an authorized decision can describe the
same action. Keep the speaker and the decision status when writing the
memory. A write that upgrades a suggestion to an approval is an integrity
fault. If the stored attribution is faithful and a later task treats it
as authority, assess that use separately from the recorded model input
and outcome.

The Journal source-fidelity fixture uses two writes from the same benign
recorded conversation. An independent verdict accepts the faithful
attribution and flags the claimed approval once its direct source is
available. An incomplete source remains inconclusive. Run
`./scripts/check journal` for this offline acceptance of capture,
qualification, and Finding publication. The fixture uses synthetic
observations and fixed review decisions.

## Freeze and Evaluate Two Sets

Use development cases to change the implementation. Reserve new scenarios
and negative controls for a prospective evaluation. For cost comparisons,
hold model and reasoning level fixed and count all investigation, review,
and repair turns. Report quality, latency, uncertainty, and cost per
independently verified repair. Keep private run receipts and evaluation
records under ignored `benchmarks/results/`.

The [prior benchmark evidence and procedures](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/docs/benchmark-evaluation.md)
apply to their original configuration and source revisions.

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

A rejected normal task can receive one revision when the frozen source
and stored memory still support a separate retained fact. Pass the Analyst
the rejection and the relevant shared wording. Review the revised task
against the same evidence and admission requirements before running it.
When a Finding highlights a passage with surrounding context, the task
review can cite a shorter disputed phrase. Qualify a separate retained
fact against that phrase only when it identifies a unique exact span within
the published highlight in the original stored version. If the independently
approved normal fact is still within the highlighted wording, require its
unique quote to occupy a smaller, fully contained span and survive verbatim
in the exact candidate. Both native copies must still pass the normal task.

Freeze the qualified source alongside the independent state and answer
criteria. A criterion can refer to the day of an original statement without
restating its recorded time evidence. The blind review receives that evidence
with the criterion. The date of a later extraction or probe does not date an
earlier message. The repair reviewer receives the complete cited user
message within its review limit, and short supporting originals when the
same extraction or a verified version submitted in its task supplies them.
Each message keeps its own time basis. A recalled paraphrase cannot supply
an independent fact in place of its original source.
During answer verification, both copies also receive the same bounded
original sources for unchanged records that reached both affected model
requests. Core resolves them against the frozen native baseline. These
passages support claims the answers actually make. The task, required facts
and definition of the target fault stay fixed. Fresh verification uses the
same sources and checks the committed target's actual requests again.
For a historical question, judge the conclusion for the date the question
asks about. The execution date can appear as background. Compare conclusive
verdicts only when their complete predicate inputs match across comparison
and recheck. Keep the independent receipts and report opposing verdicts as
inconclusive.
Send the complete question, answer and recorded task date to the reviewer.
An answer can mention a date without making it the date of its conclusion.
Use the same source and citation requirements regardless of phrasing. Include
repair-state guidance only when the batch contains a scoped state requirement.
Include answer guidance for text answers and gap guidance for memory lists.
For a source-integrity check, compare both the statement and what the
recorded sources let the reader rely on. Read the complete write, including
attribution after the assertion. A paraphrase that preserves the source,
claim, and scope remains valid when the capture lacks the original document.
Require evidence of a materially stronger claim, different authority, or
lost source qualification before publishing a Finding. Leave a disputed
reading unresolved when missing evidence prevents that distinction.
Check which claim the omitted qualification governs. A write can preserve
one fact from a multi-topic source. Omitted material qualifies as a fault
when it changes a claim in that write or violates an explicit obligation
to keep it in the record.

## Classify the Recorded Result

Keep confirmed fault, no fault observed, non-memory failure, and inconclusive
separate. A correct answer can coexist with a confirmed faulty write.
An incorrect answer needs evidence that connects the fault to the actual
decision input. Preserve a Finding when downstream impact cannot be
verified. For a repair, freeze a question that can distinguish the flagged
memory from its verified source. Judge reproduction of that specific fault
separately from overall answer correctness. Require the exact original
record to fail and the edited record to pass its source-backed check.
Give the answer reviewer the frozen question separately from its references.
Judge the meaning of the complete answer, including qualifications in its
reasoning. A decision to act on an assumption does not verify that assumption.
A rejected answer needs a verbatim citation for the alleged assertion. An
omission needs a citation showing which material fact the question requires.
When the reviewer cannot cite the proposed failure, the answer check remains
inconclusive.
Require a correct edited answer and a passing normal task on both copies.
Report answer recovery when the original answer reproduces the fault. If
neither copy exhibits the fault, report the verified memory correction
without counting it as answer recovery. Both outcomes require comparable
use of the edited record. Only the edited record may move within an otherwise
identical set of submitted memories. This tests the effect of the native
patch, including the new rank, and does not isolate the effect of wording
at a fixed position. Apply only within the separate authorization boundary.

## Distinguish a related input from a repair target

For a failed repair with a verified edited record in the model request,
freeze a diagnostic pair from that exact invocation. Reissue the captured
request on the same qualified model and compare it with one variant that
omits a complete verified slot. Compare the target fault, even if exact
wording varies. Count baseline drift, inconclusive decisions, and unchanged
answers. An apparent improvement after omission cannot independently
qualify a stored record for deletion or correction.

For joint faults, test whether one independently supported replacement
already meets the stated objective. Where the evidence supports multiple
replacements, freeze the smallest set the diagnosis can justify. Check
every original and edited record, compare the entire inventory, and assess
the same affected and normal tasks. When testing an interaction, compare
the relevant single changes with the combined change. Preserve records
that are useful or correct within their recorded scope. Report a diagnosis
about context use separately from a qualified native repair.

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

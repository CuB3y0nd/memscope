# Configure registered memory checks in Workbench

The MVP needs check settings operators can understand and change without a
compiler. An evidence profile determines which committed observation and
related evidence Core can verify. Operators choose the question, source, and
trigger in Workbench. Presets supply starting questions. Editing a question
changes the independently reviewed condition and keeps the evidence scope.

The first profile binds a confirmed memory write to its qualified original
inputs. Core resolves the same evidence for selected and continuous checks
and freezes the approval and actual subject on registration. Continuous
admits matching writes committed after activation. Missing evidence produces
an inconclusive result. Text questions wait for independent review. Storing
the settings grants neither model dispatch nor repair authority.

Edits create immutable approval revisions. Each historical result retains
its approved question and evidence cut. Core validates quoted evidence
before exposing a public Finding. The former language and editor are retired. Their comparison baseline is preserved in Git history. This decision supersedes [ADR 0006](0006-adopt-memspec-for-independent-checks.md). [Check API](../journal-contract.md#prepare-and-run-a-check) · [Verification](../checks.md)

## How each consumer selects a check

| Responsibility | Current owner and evidence |
| --- | --- |
| Describe a supported check | The [registered profiles](../../crates/memscope-core/src/checks/profile.rs) declare the observation, available source, applicable references and admission mode. A question can narrow an interpretation. It cannot add an observation type or grant. |
| Define the operator's requirement | [Workbench](../checks.md#check-approval-and-admission) previews the exact fields and gaps on a real record. The operator approves an immutable revision. Presets set editable questions where meaning matters. The fixed completion check compares the recorded terminal state. |
| Execute or repeat an obligation | [Core registration](../../crates/memscope-core/src/checks/registration/mod.rs) owns idempotency, evidence resolution, coverage and review requests. Both selected and continuous paths use it. The [private owner worker](../../crates/memscope-server/src/bin/memscope-worker/checks.rs) and public HTTP operations have distinct authorization. |
| Supply an independent reference | Keep the approved input, provenance, scope and applicability separate from the question and the observed subject. The [reference contract](../../crates/memscope-protocol/src/check/reference.rs) binds each planned slot to its actual execution when verified. |
| Confirm and investigate | The reviewer answers only the approved request. Core checks publication eligibility and original positions. A Finding can expose approved evidence. The Analyst starts from the remaining question under a separate grant. |
| Compare and apply | [Native verification](../runner-isolation.md) binds actual checks and both independent copies to a frozen plan. Owner approval, application and fresh verification have distinct records. The testing harness receives no authority to apply its own proposal. |

There is no free-form program, compilation endpoint, editor, compatibility
parser or compiled-plan table on this path. Keep the
[pre-change tree](https://github.com/CuB3y0nd/memscope/tree/fe6be71c6a5a3b6f794fc0b2d7644d30155abadd)
separate for [matched replay](../research/registered-checks.md#which-judgment-survived-the-change).
A fresh development database starts at the initial schema. An operator
must approve the new deployment independently. Approval revisions record
operator decisions and do not version the wire format.

## How to interpret an offline export

The retired Python extraction and recall reports could join a candidate
to a write by shared operation and text, then carry that association into
an absence judgment. Those facts cannot identify the actual producer
order or the precise result binding. Keep raw schema counts and held
benchmarks for evaluation. Use the same [verified historical evidence](../memory-evidence.md)
as Workbench for identity, scope and coverage. Treat missing write or
request links as gaps. A missing write requires its own evidence of a
retention obligation and completion before an omission can be confirmed.

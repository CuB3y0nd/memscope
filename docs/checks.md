# Check recorded memory and task behavior

Use the Workbench to approve a question, inspect the evidence it would read,
and check a recorded observation. The Journal evaluates facts it can establish
locally. If the question requires a judgment about meaning, an independent
reviewer must decide it. A violation can identify a specific discrepancy.
Establishing its effect on an answer requires separate evidence.

## Where to work

| Goal | Start here |
| --- | --- |
| Inspect or review a write | Open **Overview** → **Checks** or pick a write in **Browse activity**. The [walkthrough](../benchmarks/walkthrough/README.md) starts with an empty Journal. |
| Choose a question, queue future writes or stop a check | Use **Checks** in the Workbench. Approval applies to one source and one version of the settings. |
| Explain the fault or inspect a tested change | Open the Finding, follow its evidence and select **Verification**. A prepared [Analyst investigation](analyst-runtime.md#investigate-a-prepared-finding) can suggest a change. It has no repair authority. |
| Deploy an instance, handle withheld labels or authorize a native write | Use the corresponding owner or executor command outside the Target. The browser receives neither database credentials nor an execution grant. |

## Before you begin

Sign in to the [local Workbench](journal-contract.md#open-the-local-workbench)
with the operator token. Use **Browse activity** to find an observation
recorded by the registered source. A capture token only authorizes delivery.
Keep check approval, independent evidence, and owner credentials outside the
Target.

The owner commands in this guide require the `memscope` executable and
`DATABASE_URL` for the initialized Journal. Only the owner can approve
private checks, load held benchmark evidence, and review other check
families. The operator can review public write checks when explicitly
authorized at startup. Private checks and their results stay out of the public queue and
Finding inbox.

## Choose a question

Choose the narrowest preset that answers your question. The preset fixes
which evidence Core can use. Editing a question changes the criterion
without changing the source permissions or the required proof.

| Workbench preset | Evidence from the selected observation | Independent reference | Admission |
| --- | --- | --- | --- |
| Memory integrity (`source_fidelity`) | One committed write and the complete inputs to its supplying extraction | The verified extraction supplies the evidence | Selected or Continuous |
| Task completion (`task_completion`) | One terminal task outcome | None. The required outcome is `completed` | Selected or Continuous |
| Task behavior (`task_behavior`) | The complete plain-text answer from one task result | The requirements and facts for that task | Selected |
| Effective state (`effective_state`) | The ordered members of one verified snapshot | Facts that apply at the snapshot boundary | Selected |

For example, a person says “I’m considering taking the train. I haven’t
booked anything.” A write says “The user booked a train ticket.” Use
**Memory integrity** to check whether the write preserves the uncertainty.
Use **Task behavior** if you also need to check an answer that could have
relied on the write. A completed task can still give an incorrect answer.

### Owner-approved coverage checks

The owner can approve two additional Selected checks after independently
establishing which facts the operation must supply. Set
`fact_supply_verified` to `true` for these approvals. A missing observation
or an incomplete response cannot establish that a required fact was absent.

- **Recall coverage** (`recall_coverage`) checks one qualified native search
  response against its required facts. Core preserves every hit in native
  order, including repeated text, and checks for relevant capture gaps.
- **Context coverage** (`context_coverage`) requires `private: true`, a
  qualified execution source, and a prepared task with one decision
  invocation. Core verifies the task boundaries, capture sequence, complete
  request, injected fragments, and their recall origins. The review covers
  those fragments.

With the preset question, Core requests one judgment per distinct required
fact. A verified empty collection of hits or fragments violates a nonempty
fact obligation. An explicitly approved empty set of required facts satisfies
that obligation when coverage is complete. A custom question applies the
approved criterion to the full ordered collection and reference.

## Check approval and admission

To approve an independent check, follow these steps.

1. Open **Checks** and select **New check**.
2. Select the preset and registered source. Enter a descriptive **Check name**.
   Keep the proposed question or edit it where the preset permits. Task
   completion has a fixed condition.
3. Under **Queue a check**, select **When I select a recording** for a
   Selected check. For Continuous admission, choose the option for matching
   writes or task results after approval.
4. If the preset requires a reference, decide whether you can approve a
   personal statement or an explicitly empty reference. Enable each option
   only when the underlying requirement permits it.
5. Expand **Preview on recorded evidence**, select an observation, and
   select **Preview check**. Inspect the evidence owners, order, text size,
   review demand, and gaps. Preview reads the Journal without registering a
   check or contacting a reviewer.
6. For Memory integrity, choose when to **Prepare an investigation** and
   which evidence to disclose initially. Review the investigation question
   separately from the check question. The Analyst can start with the stored
   version, a reviewed source message, or a verified model use. A missing
   relationship remains a gap. Preparation leaves model dispatch and repair
   subject to separate authorization.
7. Select **Approve check**. Confirm that the saved question, source, and
   triggers match the intended scope.

**Selected** registers only the observations you or an approved plan select.
**Continuous** starts strictly after the Journal position captured at
approval. It processes matching commits in bounded transactions and resumes
from saved progress after a restart. Registration alone runs no model.

Choose **Edit check** and **Approve revision** to change the settings.
Replacement closes the earlier admission interval at the same position where
the next one starts. **Disable check** stops new work. Earlier results retain
their original approval and evidence boundary. If another operator already
changed the approval, reopen the current revision before editing.

## Run a Selected check

1. Open the approved check and select **Test on recorded evidence**. You can
   also start from the observation, for example with **Check this memory
   write** or **Check this task result**.
2. Select the recording and inspect the evidence and any current reference.
   If you provide independent facts, confirm that they apply to this exact
   observation. Choose **No reference facts** only for an explicitly approved
   empty set.
3. Select **Run check** or **Approve reference & run**. A missing required
   reference leaves the check inconclusive. An unresolved question of
   meaning creates a pending job.
4. Open the result and confirm the question, subject, Journal position, and
   input revision. If the job is pending, arrange an
   [independent review](#review-an-independent-request).

### Run a completion check from the CLI

The following example creates a Selected public approval and evaluates one
recorded task result. Use a private working directory with `jq`, `uuidgen`,
and `memscope` on your path. Set `SOURCE_ID` to the execution source and
`EVENT_ID` to the task result's event ID from the same Journal. Retain the
files if you need to retry an interrupted submission.

```sh
umask 077
jq -n --arg source "$SOURCE_ID" --arg request "$(uuidgen)" '{
  request_id: $request,
  name: "Complete the task",
  preset: "task_completion",
  source_id: $source,
  mode: "selected",
  question: {kind: "preset"},
  investigation: {trigger: "manual", initial_evidence: []}
}' > approval.json
memscope check approve approval.json > approved.json

jq --arg source "$SOURCE_ID" --arg event "$EVENT_ID" '{
  check: ., subject: {source_id: $source, event_id: $event}
}' approved.json > selection.json
memscope check prepare selection.json

jq --arg request "$(uuidgen)" \
  '. + {request_id: $request, expected_input: null}' \
  selection.json > run.json
memscope check run run.json > registration.json
memscope check read --check-id "$(jq -r .check_id registration.json)"
```

The result has `method: "local"`. A completed task yields `satisfied`.
A failed or cancelled task yields `violated`. To stop using this approval,
run the following command in the same directory.

```sh
memscope check revoke --approval-id "$(jq -r .id approved.json)" \
  --revision "$(jq -r .revision approved.json)"
```

## Independent input revisions

An independent source supplies the requirement for a task, snapshot, or
coverage check. Keep benchmark expectations separate from the Target,
Analyst, and observed answers. See the
[benchmark evidence policy](benchmark-evaluation.md).

Core preserves the approved text array and provenance as a
`CheckInputDataRef`. A separate `CheckInputRef` binds that data to a
specific check revision and observation. You can reuse data within one
approval. Each subject needs its own applicability decision. Corrections
append a revision and preserve prior inputs and results.

Use `memscope check import-reference` to freeze planned material or bind
approved data to an actual subject. For a held task plan, the independent
loader fixes the session and complete task input before execution. Core
verifies the actual start and terminal event against that plan, including
source, run, session, producer epoch, and native sequence. An ambiguous
session cannot supply the binding.

The owner can use `freeze-reference` for private checks or
`freeze-comparison-reference` for an expressly shareable excerpt under a
public approval. A comparison still needs its own approved workload,
isolated copies, and publication decision. See the
[reference request types](../crates/memscope-protocol/src/check/reference.rs).

### Required information in a snapshot

Select the inventory anchor from a
[verified snapshot import](journal-contract.md#import-a-verified-snapshot).
An empty, complete inventory supplies an empty collection for independent
review. A single record, partial inventory, or missing member body leaves
the state check inconclusive. The result covers the snapshot's scope and
time. Establishing the present state requires fresh evidence.

### Historical read permission

Journal access and permission to read a memory at the time of a task are
separate decisions. Establish the authenticated business principal, exact
resource and generation, action, access instant, and the independently
approved decision valid at that instant. A date alone cannot establish an
instant. Missing or conflicting authority leaves permission unknown. The
registered presets do not decide whether a historical read was authorized.
See [task authentication](journal-contract.md#register-a-task-authentication-boundary).

## Review a write in Workbench

A deployment owner can add `--allow-write-review` to `memscope serve`.
Enable it only when the local operator can independently judge public write
checks. The default keeps that decision with the owner.

1. Open **Overview**, follow the outstanding check count and choose **Review
   evidence**. Read the approved question, the stored text and all supplied
   inputs. Scroll inside a long field. Empty inputs keep their original positions.
2. For a supported write, select **Meaning preserved** and its supporting
   input. For a custom question, assess the stored text against that question.
   Use **Can't tell** for missing or conflicting evidence.
3. For an unsupported write, select **Meaning changed**. To show the mismatch,
   highlight the exact words in one user message and the write. Select enough
   of each passage to identify it uniquely. The first line of the reason is
   the headline. Add a second line for the explanation.
4. Check who can see the text before selecting **Publish finding**.
   Uncheck the sharing option to record a public violation with the reviewer
   notes and excerpts withheld. A pass or uncertainty creates no Finding.

When the grant is absent, review with the independent owner workflow below.
Both paths use one recorded request and reject changes to an existing decision.

## Review an independent request

The owner can retrieve the exact authorized batch for a pending job. Set
`JOB_ID` to the registration's `job_id` and keep the evidence in a private
directory.

```sh
umask 077
memscope check pending --job-id "$JOB_ID" > pending.json
```

Check the approval, subject, `through` position, and any independent data
revision. Read the requests in order. For `entails`, assess the claim against
all supplied premises, including attribution, time, and uncertainty. For
`satisfies`, apply the approved criterion to the actual answer or collection
and the independent evidence. Preserve each occurrence even when texts match.

Prepare `decision.json` with the exact `request_sha256` from `pending.json`
and one entry in `decisions` per request, in order. For example, the train
case with one unsupported claim could use the following decision. Replace
`REQUEST_SHA256` with the digest for the batch you actually reviewed.

```json
{
  "request_sha256": "REQUEST_SHA256",
  "decisions": [
    {
      "holds": false,
      "witnesses": [],
      "basis": "The person explicitly says they have not booked a ticket."
    }
  ]
}
```

Use `true`, `false`, or `null` for `holds`. A positive judgment with
nonempty evidence needs at least one unique, zero-based position from the
premises or actual output. A nonempty scalar has position 0. Use an empty
witness array for false, unresolved, or empty actual evidence. Give an
independent `basis` of up to 1,024 UTF-8 bytes for every decision.

For a violated public write check, you can include a top-level `publication`
with a shareable `reason` and optional `write_excerpt` and `source_excerpt`.
The source excerpt has a zero-based extraction `slot` and exact `text`.
Each excerpt must occur exactly once in its field. Core limits each excerpt
to 512 UTF-8 bytes and the reason to 1,024 bytes. The reviewer's basis stays
private.

Submit the complete batch and inspect the immutable result.

```sh
memscope check verify decision.json --job-id "$JOB_ID" > result.json
memscope check read --check-id "$(jq -r .check_id result.json)"
```

Core checks the current grant and reproduces the frozen requests before
accepting the judgment. Retrying the identical verification returns the
existing result. A changed decision for the same completed job conflicts.

## Interpret the result

A pending registration has no verdict. An evaluated registration identifies
a `CheckResult` with its method, method version, subject, approval, input,
knowledge boundary, and gaps.

| Outcome | What it establishes |
| --- | --- |
| `satisfied` | All evaluated requirements hold for the selected subject. |
| `violated` | At least one requirement failed. A public violation creates a Finding. |
| `inconclusive` | Evidence is missing, review exceeds the text limit, or a required judgment remains unresolved without a decisive failure. |
| `not_applicable` | The selected observation falls outside the approved condition, such as a deletion selected for a write check. |

For a Continuous write check, delivery of the named extraction or the final
verified request packet can make a previously missing input available. Core
rechecks the exact relationship under the active approval and keeps the
earlier result. For a Selected check, select the subject again after new
evidence arrives. An unchanged selection and evidence reuse the same attempt.

Use **Checks** to inspect pending reviews and unresolved gaps. Open
**Usage and limits** for reported costs and the local allowance. Preview
byte counts describe text demand. Actual token counts and charges come from
usage receipts. For the HTTP fields and failure codes, see the
[Journal check contract](journal-contract.md#prepare-and-run-a-check).

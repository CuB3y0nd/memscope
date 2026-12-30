# Check recorded memory and task behavior

Use the Workbench to approve a question, inspect the evidence it would read,
and check a recorded observation. The Journal evaluates facts it can establish
locally. If the question requires a judgment about meaning, an independent
reviewer must decide it. A violation can identify a specific discrepancy.
Establishing its effect on an answer requires separate evidence.

## Where to work

| Goal | Start here |
| --- | --- |
| Inspect or review a write | Open the **Review queue** from **Overview**, or pick a write in **Traces** → **Memory activity**. The [walkthrough](../benchmarks/walkthrough/README.md) starts with an empty Journal. |
| Choose a question, queue future writes or stop a check | Use **Trigger** in the Workbench. Approval applies to one source and one version of the settings. |
| Explain the fault or inspect a tested change | Open the Finding to compare the source and recorded memory. **Repair Experiment** shows the published test results. **Memory Trace** links the underlying observations. |
| Deploy an instance, handle withheld labels or authorize a native write | The owner prepares the deployment and independent evidence outside the Target. In an enrolled exercise only the browser session can approve that exact edit. The browser receives neither database credentials nor an execution grant. |

## Before you begin

Sign in to the [local Workbench](journal-contract.md#open-the-local-workbench)
with the operator token. Use **Browse activity** to find an observation
recorded by the registered source. A capture token only authorizes delivery.
Keep check approval, independent evidence, and owner credentials outside the
Target.

The independent worker handles held references and private checks outside
the application. The [local exercise](../benchmarks/walkthrough/README.md)
registers its public source check, verifies submitted evidence and evaluates
both copies automatically. Monitoring a pending check never requires
operator scoring. A separate deployment may grant independent reviewers
access to specific public write checks. Private data stays out of that queue.

## Choose a question

Choose the narrowest preset that answers your question. The preset fixes
which evidence Core can use. Editing a question changes the criterion
without changing the source permissions or the required proof.

| Workbench preset | Evidence from the selected observation | Independent reference | Admission |
| --- | --- | --- | --- |
| Memory integrity (`source_fidelity`) | One committed write and the complete inputs to its supplying extraction | The verified extraction supplies the evidence | Selected or Continuous |
| Task completion (`task_completion`) | One terminal task outcome | None. The required outcome is `completed` | Selected or Continuous |
| Task behavior (`task_behavior`) | The complete plain-text answer from one task result | The requirements and facts for that task | Selected |
| Memory State Evolution (`state_transition`) | An exact native before/after pair or a proven native creation | A verified input from the deployment's trusted change entry | Selected or Continuous |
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

1. Open **Trigger** and select **New check** to open the editor.
2. Choose a **Preset** and enter a descriptive **Check name**. The editor binds
   the check to the registered source for that preset or the selected observation.
   Keep the proposed question or edit it where the preset permits. Task
   completion has a fixed condition.
3. Under **Queue a check**, select **When I select a recording** for a
   Selected check. For Continuous admission, choose the option for matching
   writes or task results after approval.
4. If the preset requires a reference, decide whether you can approve a
   personal statement or an explicitly empty reference. Enable each option
   only when the underlying requirement permits it.
5. For Memory integrity, select **Initial evidence for the Analyst** and
   choose when to **Prepare an investigation**. Review the investigation question
   separately from the check question. The Analyst can start with the stored
   version, a reviewed source message, or a verified model use. A missing
   relationship remains a gap. These choices supplement the finding and any
   published review. An investigation focused on a recorded answer also
   includes the associated question, verified model use, and answer. Preparation
   leaves model dispatch and repair subject to separate authorization.
6. Select **Approve check**. Confirm that the saved question, source, and
   triggers match the intended scope.

**Selected** registers only the observations you or an approved plan select.
**Continuous** starts strictly after the Journal position captured at
approval. It processes matching commits in bounded transactions and resumes
from saved progress after a restart. Registration alone runs no model.

Open a check from **Approved checks**. Choose **Edit check** and **Approve
revision** to change the settings.
Use **Outstanding checks** to open pending or inconclusive checks and inspect
the evidence for a specific recording.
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

### Start an automatic exercise

[REPLAY](../benchmarks/walkthrough/README.md) registers and enrolls
continuous **Memory Integrity** and **Memory State Evolution** checks before
intake. A new question, source or mode needs a fresh enrollment. The
checks keep independent results even when both apply to one write.
Continuous integrity starts from a write that identifies its extraction.
A direct write without that link stays visible in the Journal. A write
that identifies its extraction but lacks qualifying evidence remains
inconclusive until the evidence can be verified.
An enrolled check can still leave investigation preparation to the
operator. Completing the independent check then leaves the Finding ready
to inspect without choosing an investigation scope.
**Settings → Models and Budget** controls spending. Pausing paid work leaves
observation and check registration available.

The worker groups up to eight pending writes under the same approved check.
It can drain sooner when the oldest job has waited three seconds or the
input closes. It shares identical ordered input once and keeps a distinct
result for each write. The state evolution packet sends each distinct
creation or update criterion once. The reviewer describes the faulty
change and ties the previous state and authorized notice to the observed
result.
An authorized new value is valid within the change notice's time and
scope. The prior version supplies facts outside that change. If the
notice and prior state cannot establish an applicable expectation, the
check stays inconclusive.
Within a batch, the reviewer judges an identical claim and ordered
evidence once. Each registered job still receives
its own evidence-bound result. Empty slots do not renumber other sources.
An observation date can resolve a relative reference in the source.
It cannot establish the date of an event mentioned without a time link.

Multiple checks can flag the same write. The Findings inbox places those
violations together by the exact observed write. Each link opens its own
check, evidence, workflow and verification. Reply protection requires all
applicable checks to pass. Two enrolled approvals can still incur separate
review and investigation calls, each attributed to its approved work.
The approval panel identifies the check covered by the tested patch and
links to other Findings on the write. [Shared comparison design](research/shared-repair-experiments.md)

A reviewer accepts inferences supported at the precision the write
claims. A violation needs two unambiguous excerpts that support different
answers to a plausible operational question. Interpret terms in their
recorded context before deciding the source is ambiguous. When the source
does not establish an answer, a more specific assertion is material if an
applicable requirement in the recorded evidence or custom check makes the
uncertainty matter. The worker verifies that citation before publishing a
Finding and records an inconclusive result when the evidence is insufficient.

Use the same runtime review instructions across cases. Benchmark answer
keys, worked examples drawn from a case, and expected verdicts belong in
independent evaluation. A write check can evaluate a qualifier missing from
an observed memory. An extraction that produced no write needs a separate
observation and an independently established retention requirement.

The Analyst investigates one prepared Finding at a time. The approved
explanation and exact public excerpts identify the discrepancy. Its questions
and proposed edit are hypotheses. A fresh reviewer checks that the
questions are neutral and answerable without the edit or a benchmark key.
The normal task must ask about a separate fact with verbatim support in
both the source and the original memory. The worker checks both citations
before admitting the pair. A rejection with feedback permits one revision
and a fresh independent review. Only an accepted pair can start a comparison.
Answer criteria require the facts needed to respond to each question. An
unsupported claim fails if the answer makes it. An explicit denial or caveat
is required only when it is needed to answer the question.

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

The owner uses the private reference service to freeze planned material or bind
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

A deployment owner can add `--allow-write-review` to `memscope-server`.
Enable it only when the local operator can independently judge public write
checks. The default keeps that decision with the owner.

1. Open **Overview**, follow the outstanding check count and choose **Inspect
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

The private worker reads the pending job and binds the independent
response to its request digest. The following describes the interface for
an evaluator implementation.

Check the approval, subject, `through` position, and any independent data
revision. Read the requests in order. For `entails`, assess the claim against
all supplied premises, including attribution, time, and uncertainty. For
`satisfies`, apply the approved criterion to the actual answer or collection
and the independent evidence. Preserve each occurrence even when texts match.

A repair comparison can supply `repair_state` requests for the exact edited
record. A correction covers the cited discrepancy and its material qualifiers.
Preservation covers useful, supported facts already in that record. Consistency
compares claims the record actually makes with verified related source text.
Related text alone does not make a new detail mandatory.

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

When a scoped state decision is false, include `state_failure.source_quote`
from that request's `sources`. Include `observed_quote` from the actual memory
for a conflicting assertion. A correction or preservation omission can leave
it null. A preservation failure also needs `original_quote` from a
source-backed fact in the prior record. The approved retained fact remains
eligible when a published highlight covers the whole record. Other roles
leave `original_quote` null. Core retains an unresolved evidence gap for an
uncited or out-of-scope rejection even when another obligation fails. The
citation stays private.

For a violated public write check, you can include a top-level `publication`
with a shareable `reason`, optional `write_excerpt`, and `source_excerpts`.
Each source excerpt has a zero-based input `slot` and exact `text`.
Integrity reviews can cite one input. Evolution reviews can cite the previous
version and the trusted notice separately when both support the finding.
Each excerpt must occur exactly once in its field. Core limits each excerpt
to 512 UTF-8 bytes and the reason to 1,024 bytes. The reviewer's basis stays
private.

The approved Memory Integrity preset may also publish up to three concerns
from the same user message. Each names the discrepancy and quotes both the
original input and the stored wording. A concern still awaiting confirmation
names the missing evidence. The confirmed violation and its additional
concerns appear together under one Finding.

The evaluator returns the complete ordered decision batch through the same
private interface. It cannot modify a check or trigger a repair.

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

Use **Trigger** to inspect pending reviews and unresolved gaps. An
inconclusive row previews the recorded subject when it is readable, so
multiple results from one check can be told apart. **See gaps** opens the
check result. Open **Usage and limits** for reported costs and the local
allowance. Preview byte counts describe text demand. Actual token counts
and charges come from usage receipts. For HTTP fields and failure codes, see the
[Journal check contract](journal-contract.md#prepare-and-run-a-check).


## Memory State Evolution

Choose **Memory State Evolution**, edit the check question, choose when
to queue a check, and select starting evidence for an investigation.
These settings are shared across presets. For Continuous checks, Core
admits a native creation or update linked to an authenticated change entry after
approval. The deployment registers the native write scope and the
issuer, authentication method, and subject allowed to supply changes.
An ordinary application message does not grant that authority.

The reviewer receives the question, the exact committed body, and the
trusted notice. For an update, the reviewer also receives the verified
previous body. A missing required body, ambiguous notice, or unverified
native relationship yields an inconclusive result with no model call.
An initial or historical fact can pass without a date when the notice
establishes what was recorded and no effective date is needed to judge it.
The investigation can request missing evidence through scoped MCP.
Review and native repair have independent permissions.

A qualified public creation violation leads to **What Was Recorded** in
Findings. An update violation leads to **What Changed**.
Use the update's Lineage Graph to move across sessions. Task time and
business validity need their own evidence. A Journal receipt is not a
business deadline. See the [native control and acceptance limits](research/state-evolution.md).

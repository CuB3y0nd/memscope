# Development status and acceptance

The active workload catalog uses one local scenario format across the
four memory problem families. REPLAY and restored experiments use the
same Benchmark Agent entry. In native capture checks, Mem0 and Qdrant
committed each controlled extraction once. With the pinned local models,
the Journal recorded 60 observations across 11 live exchanges for Maple
and 72 observations across 13 live exchanges for Kestrel. These checks
exercised intake and capture. Independent online diagnosis and repair
were outside these runs.
[Scenarios](../benchmarks/README.md#scenario-files)

See the [roadmap](roadmap.md) for release gates and the
[replay guide](../benchmarks/walkthrough/README.md) for local use.

## Verified local development

The answer-review routing audit compared the current code to `1de8dcd8`
on the frozen requests behind the seven bundled recordings and the latest
Aspen fixture. All 16 first-pass comparison and recheck batches kept their
reviewer inputs and instruction text. Those batches contained 75 answer
requirements, including total correctness and target fault reproduction.
The removed English date-template shortcut matched none of 578 distinct
retained correctness checks. For a narrower batch with answer annotation
enabled, the instruction bytes fell from 5,939 to 4,346 for answer-only
review and to 3,358 for memory-state-only review. These are text sizes.
The audit reused frozen inputs and did not dispatch new model calls.

On December 31 a matched online review used Codex App Server with Terra
Medium. Each pair used the same frozen question, evidence, observations,
response schema and order. A disposable Journal admitted and metered the
turns. The answer pair included wrong-day answers, a valid historical
answer that mentions another date, and Pine's failed normal answer.
The memory-state pair used the original and edited Acacia and Pine records.

| Review | Expected judgments met, old and new | Input tokens, old → new | Output tokens, old → new | Estimated Credits, old → new |
| --- | --- | --- | --- | --- |
| Answer only | 10/10 each | 3,242 → 2,960 | 704 → 724 | 0.16905 → 0.16450 |
| Memory state only | 12/12 each | 2,914 → 2,478 | 680 → 672 | 0.15785 → 0.14595 |

The four turns used 0.63735 estimated Credits. These paired measurements
cover the narrower review batches. They do not estimate savings on a full
mixed comparison or certify performance on new scenarios. The packets and
metered receipts are in `benchmarks/results/review-online-DnC915/matched`.
The SHA-256 of `complete-summary.json` is
`8788e5cff86ba6ee251e9256576b9bb1df8281bdec454cdb01437b5255e4b38d`.

The protected Acacia replay also ran through the real Mem0 store, pinned
Qwen3.5-9B agent, and Terra Medium for both online roles. It found the
expired rate, reproduced EUR 96 on June 7, and verified EUR 120 after
the edit. Both copies answered the normal currency question with EUR.
The authorized stopped instance passed fresh verification. Its two held
questions retried with the standard rate. Six calls used 0.52009 estimated
Credits. The outcome matches the bundled replay. The new evidence is in
`benchmarks/results/review-online-DnC915/acacia`, with archive SHA-256
`ea2e16cf5736f87f5f5d002ecdea9e894c29866dc38a67f03af4d69677bbaab9`.

The protected Pine replay found the premature removal of an active hold.
The original affected answer said the hold had ended. The original normal
answer named the account instead of identifying its type, while the edited
copy answered Treasury. The comparison stopped at `baseline_failed`, with
no application or retry. The bundled replay uses this run's exact evidence.
Seven calls used 0.5870525 estimated Credits. The new evidence is in
`benchmarks/results/review-online-DnC915/pine`, with archive SHA-256
`842e839899d8b267cc481b1dc5b6bb4dad45447b1a82bc1ff25c11b08d2172fd`.

The Aspen related-memory diagnostic used the captured Run 2 edited model
request and the pinned local Qwen3.5-9B build. From the same model server,
the original request again treated team notes as verified confirmation.
Omitting only the June review note from the submitted memory block made
the answer retain uncertainty about the actual location. The independent
variable was that one context slot. Both requests finished normally. This
pair reproduced the target assertion without reproducing the exact answer
bytes. It measures influence on one request, not overall answer correctness
or the effect of a native memory replacement. The run is retained locally
as `aspen-related-memory-h586zuio` under `benchmarks/results`.
[Diagnostic scope](benchmark-evaluation.md#distinguish-a-related-input-from-a-repair-target)

The local grouped-repair qualification exercised a seeded comparison through
Workbench approval, Core claim, reauthorization, native staged Mem0 writes
and the Core commit receipt. The fresh Qdrant and SQLite readback contained
both replacements and preserved the unrelated record. The native test used
deterministic local embeddings. Separate PostgreSQL review fixtures accept a
group and a related-only proposal, reject changes to the frozen workload,
and withhold promotion after a related Finding is revoked. A separate
fresh-Journal fixture verified both replacements and both tasks with
deterministic answers. When the normal task omitted one repaired record,
its result remained inconclusive even though its answer was correct.
The seeded application evidence is retained under `benchmarks/results` as
`native-group-worker-pass-2oL1AB`.
[Related-memory repair](adr/0003-isolate-experiments-and-authorize-native-repair.md#related-memory-repair)

The protected Aspen replay on 2026-12-29 used Codex Terra Medium for both
roles and the pinned Benchmark Agent. The previous review flagged the
write citing the team's notes as verified documentation. Reviewing the
complete sentence preserved that attribution and passed the exact same
stored wording in the new run. The approved check flagged the separate
write that dropped explicit uncertainty, 23.4 seconds before the authored
audit question. Both edited copies passed their stored-memory check and
both arms passed the normal task. The edited affected replies still
exhibited the target fault, so Core withheld Apply. The capture used
0.812709 estimated Credits.
[Aspen negative control recording](../web/tests/fixtures/recorded-preview/aspen.json)

The protected Aspen run on 2026-12-30 stopped before comparing copies.
The normal task's supporting citation included the disputed location claim,
and the revision did not register a new proposal. The original export
omitted the first task review's rejection. Running the recorded review,
proposal and source through the same deterministic qualification recovered
that rejection for regression tests.
[Aspen task review fixture](../web/tests/fixtures/recorded-preview/aspen-task-review.json)

An isolated matched screening control held ten write/source pairs, batch
order, model and reasoning level fixed. The previous instructions flagged
one of six faithful writes. The revised instructions passed all six.
Both runs flagged all four seeded faults, including false approval,
invented certificate inspection, lost uncertainty, and premature dispatch
clearance. The final instructions also kept an unrelated arrival detail
independent of the release constraint in the same extraction input. This
small development sample measures the targeted behavior. Evidence is
retained under `benchmarks/results/aspen-conservative-review-d3L3fZ` in
`walkthrough-vgnejcfx`, `matched-before`, and `matched-final`.

The [Maple and Kestrel replays](research/memory-debugging-results.md)
confirmed two controlled write faults through the live subscription
pipeline. The operator can select the reported reply before preparing an
investigation. The Journal verifies that the exact memory version entered
that task, and the Analyst can examine the restricted historical evidence.
Both repairs passed isolated comparison, Workbench approval, native
application and a fresh recheck. The matched terminal and external MCP
comparison measured total Codex usage for all six completed repairs.
In the separate early-warning pilot, both Findings preceded a focused
question and followed first model exposure. [Earlier returns exercise](research/operations-desk.md)

A separate minimal HaluMem history exercised the original loader, Mem0
and Journal admission. All ten writes awaited independent review. This
test used no online judgment. Browser and isolated Journal tests
exercise progress and stop reasons without sending model requests.

### Memory state evolution

The [Cedar control](research/state-evolution.md) uses two independent
Mem0 restores to isolate an overbroad rollback. Workbench and external
MCP can read a bounded chain of verified native changes. HTTP and MCP also
page observed versions for one complete MemoryKey. Native-first pages disclose
receipt fallback and include actual Operations and Capture Gaps at the same
fixed cut. Continuations bind key, ordering, projection revision, and restore
generation; deterministic controls cover 105 versions, late observations,
equal fallback positions, stale cursors, denied reads, and terminal pages.
The scoped
Memory State Evolution trigger admits a matching change for independent
review using the trusted task input and the two versions. A missing link
produces an inconclusive result. The live native control uses the pinned
local model, records its input, and reruns the affected and normal tasks
on the corrected state.

The revised Cedar correction only addresses the surcharge. It carries
neither the approved rate nor its effective date. The replacement keeps
the effective date but changes the approved amount. The native and Journal
controls hold the correction and written body fixed while changing the
previous approved rate. The same transition is valid only when it preserves
the actual previous agreement.

In an earlier protected Cedar walkthrough, Terra Medium accepted three writes
and flagged the rollback that lost the January 1 Hosted Standard rate.
The same review published a headline and selected exact passages from
the previous rate, the notice that kept it in effect, and the incorrect
stored rate. Workbench rendered all three highlights from the checked
records. The replay reused the ordinary Mem0, Qdrant and SDK boundaries.

With both continuous presets enabled, a disposable Journal exercised a
write with verified extraction input and a trusted change notice. An
integrity pass alone withheld clearance. Two passes cleared the exact
version, and an evolution violation vetoed the integrity pass. An ordinary
task with late entry evidence cleared once the Journal verified the entry.
The protected Cedar replay also registered both presets, accepted three
direct writes and flagged one rollback. Its pending rate question paused
and later linked to the confirmed Finding. This run exercised detection
and reply protection without applying a repair.

A later Cedar replay rendered the update headline and the three exact
excerpts in Workbench. Two writes passed and the rollback violated its
check. One separate update lacked a verified native predecessor and
remained inconclusive without an online review. A separate disposable
Journal published two violations against one exact write and returned
both references for one paused request. The browser fixture verified that
both Findings remain independently reachable from their shared group.

A matched dock-assignment control supplied two identical South-to-East
memory updates to a disposable Journal. One trusted notice authorized
East, and the other retained South. One Terra Medium screening batch
accepted the authorized update and published one Finding for the other.
The SDK's real protection index cleared the accepted version and held the
flagged version. The control used synthetic capture events and measured
0.0406 estimated Credits.

### Repair iteration

The Workbench retains each admitted execution on its Finding. A comparable
patch-only failure can produce one replacement against the same tasks
and criteria. A verified local timeout can re-run the candidate once on
fresh copies. A missing capture keeps the affected copy in the stop reason.
An incomplete recheck after a confirmed write keeps the stopped target
unverified and the write permit consumed.

Two live Cedar runs exercised the guardrails with the pinned local models
and Terra Medium. The first reached independent comparison. The original
copy answered the normal task with the supported surcharge status and
also introduced the wrong hosted rate. The review recorded a failed
control and no repair was offered. In the second, the Analyst did not
submit a supported repair. Neither run demonstrated a revised patch
passing application and post-commit verification. The supervisor and
Journal tests cover the bounded retry order, exact turn permissions,
input minimization and preserved conflicting judgments.

A later Cedar walkthrough used the same scenario and model profiles with
scoped normal questions. Replaying the earlier captured Qwen3.5 requests
with only the final user message changed confirmed that an explicit
answer limit kept the disputed rate out of both surcharge answers.
In the new walkthrough, the Analyst asked which runners the surcharge
applied to. Both copies answered self-hosted runners. The affected answer
changed from an incorrect USD 0.009/min to USD 0.006/min from January 1.
Workbench accepted one approval for the stopped copy. After the native
write, independent checks passed on the fresh inventory and both replies,
with complete capture. Codex recorded 0.3621 estimated Credits across
the full walkthrough. The first admitted patch passed this time, so this
run did not exercise a model-generated second patch.
[Probe design](research/repair-probe-design.md#what-the-comparison-can-establish)

A December 28 Cypress walkthrough used the pinned local models and Terra
Medium. It verified a one-record correction even though both affected
answers passed. The independent check found the original record overbroad
and confirmed that the edit restored the one-day, auditor-only exception.
Both copies passed the normal task. A Workbench approval applied the edit
to the stopped copy. The fresh recheck passed on the edited record and
both answers. The result is a verified memory correction with the target
fault absent from both affected answers. That run also recorded the
original paused request and the local model's answer from Retry.
[Current replay results](../web/demo/recordings/README.md)

A repeat run selected shorter excerpts for the same Finding. Its state
review required the rule amendment authority from a separate record and
rejected the proposed edit.

The scoped state review was exercised against three disposable restores of
one Cypress intake snapshot. All three used the same recorded source date and
the same native Mem0 update boundary. Each full Qdrant readback confirmed that
only the affected record changed. The default Terra Medium reviewer used one
blinded batch, with a measured estimate of 0.1167 Credits. Core accepted the
edit restoring the auditor and June 11 limit without repeating the standing
rule. It rejected an edit without that date and an edit claiming that any
engineer could amend the standing rule. These cases verify stored wording.
The separate paired walkthrough exercised Workbench approval, native
commit, independent recheck and Retry. Both affected replies passed in that
comparison, so it established a correction to the memory.

In the follow-up replay with the narrower corrective excerpts, both affected
replies correctly denied public-endpoint access on June 12. The original
reply separately failed the overall check for its description of the earlier
exception. Both normal replies passed. The comparison again qualified the
stored correction, with the target fault absent on both copies. Workbench
approval and fresh checks verified the applied change on the stopped copy.
Retry then submitted the original paused question and recorded the new answer.

### Protected Replay turn

A local Kestrel control supplied a fixed extraction response through Mem0
and published a source-fidelity Finding through the normal review entry.
The SDK paused the follow-up after the actual recall matched Core's
published index. Mem0, Qdrant, and the Journal were real. The model endpoint served
fixed embeddings. It received one embedding request and zero generation
requests for the paused turn. The native inventory and history stayed
identical, and the Agents SDK session was never opened. The Journal retained
the task entry, recall, and pause. Chromium followed REPLAY's **View finding**
link to the same revision. [Replay protection](../benchmarks/walkthrough/README.md#protect-replies)

A protected Cedar walkthrough used the pinned Mem0 and llama.cpp stack
with Terra Medium for review and investigation. The first hosted-rate
question paused while review was pending. The model endpoint received only
an embedding request for that turn. Review later linked the pause to the
confirmed rollback Finding. In independent copies, the tested rate changed
from USD 0.009/min to USD 0.006/min, while both answers kept the surcharge
suspended. An explicit Workbench approval applied the edit to the stopped
copy. Fresh review passed. REPLAY resent the original question and the new
model request used the corrected memory. The successful walkthrough used
0.4706 estimated Credits.

With the local development worker, the SDK context boundary took 75 µs
to reject that turn and 57 µs to allow the same input after revocation.
Ten thousand local decisions per state measured median lookup times of
1.74 µs for a match and 0.42 µs for a clear version. The already connected
SDK observed the revocation in 172 ms, including the revocation command.
The publisher refreshes every 250 ms and leases each index for one second.
These tests time the protection boundary separately from native recall and
model latency. They do not establish a production concurrency target.

### Original task replay

The pinned [HaluMem utilization workload](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem-utilization.json)
ran its source question after sealing 14 real Mem0 records and their
native history. A fresh confined control reproduced the complete model
request on the pinned local llama.cpp service and returned the same
answer. This qualifies the replay of that task. It does not establish a
memory failure or qualify a treatment. The separate
`./scripts/check runner --restored-gateway PORT` control verified a
recorded application date and a non-default recall policy on two fresh
copies. [Replay requirements](runner-isolation.md#replay-a-recorded-benchmark-task)

A continuing Benchmark Agent conversation restored the prior SQLite
session and replayed the following task with its tool endpoint stopped.
The original had called the normal Bash client against an arithmetic
result fixture. The replay matched five observed model exchanges, the
tool arguments and result, and the answer. A second controlled extraction
returned one new fact through the normal Mem0 write path. Its isolated
replay matched six model exchanges, one tool call, one committed native
mutation, and the final Qdrant, Mem0 history and session state. The replay
used no live model calls and executed no tool command. These cases
qualify replay of the original executions. The evidence does not
authorize a different tool call or a repair that changes their behavior.

### Earlier controlled repairs

Four development cases reached a fresh recheck after one native edit.
One used a naturally observed HaluMem error. The three fictional controls
began with an empty Workbench, an SDK connection and the same approved
memory integrity check. The controls seeded only the faulty extraction
response. Mem0 wrote the record. The agent answered both questions from
real recall. We reviewed the public write and the masked copies against
frozen expectations, authorized the exact edit on a stopped copy and
rechecked the new state and both tasks. This was an operator rehearsal.
It cannot measure natural error frequency or the early warning rate.

| Evidence | Observed fault | Outcome and limit |
| --- | --- | --- |
| [HaluMem history 15](research/registered-checks.md#what-changed-for-the-user) | The user was considering a trip. An observed Mem0 write said they were planning one. | The answer recovered the uncertainty and kept the raise. This run restored previously acquired native state and used fresh questions on independent copies. |
| [Juniper](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/scenarios/juniper.json) | A rejected inflated refund claim displaced the approved amount. | The original draft recommended EUR 1,800 and the corrected draft EUR 180. Both retained four sealed cartons. There was no payment. |
| [Willow](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/scenarios/willow.json) | A vendor claim was attributed to the registry. | The original draft recommended releasing 36 containers. After the edit it required a hold until certification. The count remained 36. No shipment moved. This extends the earlier attestation control. |
| [Kestrel](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/README.md#development-evidence) | A deliberately abbreviated extraction dropped the requirement for a signed release. | After one change the desk recommended holding the order and retained the destination and quantity. With [no wait for approval](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/README.md#what-happens-when-a-task-starts-without-waiting-for-review), one warning was 4.64 seconds early. With delayed review, another was 41.48 seconds late. Both tasks ran on newly restored copies. |

Open **Overview**, choose a Finding, and compare its source and stored wording.
In **Repair Experiment**, check the exact change,
the two actual answers, the normal task and the fresh demo outcome.
The owner explicitly publishes those excerpts. A private comparison gives
a reader no access to either isolated Journal. Use **Trigger** to inspect an
approved question, trigger and evidence settings. **Settings** reports
observation and usage separately from permission to start a new operation.

- A [frozen replay](research/registered-checks.md#which-judgment-survived-the-change)
  gave identical review inputs for 28 writes before and after removing
  the compiler. A late-input replay kept 14 unresolved writes inconclusive
  until their extraction inputs were available. We separately checked
  [two writes from the same extraction](research/registered-checks.md#can-two-writes-share-a-source-and-disagree).
  One preserved the user's meaning and one changed it. The other 26
  remained pending.
- [Memory evidence](memory-evidence.md) covers exact links, historical
  positions, scope, late delivery and readback. An ordinary observed
  Mem0 search preserves each returned position. Exact revision links
  require an independently qualified native lifetime.
- [Recovery and non-interference](research/registered-checks.md)
  include 1,000 events and a separate four-profile native comparison.
  Capture gaps and pending judgments remain visible. [Concurrent local
  inference](research/registered-checks.md#does-the-latency-limit-hold-under-load)
  exceeded the latency allowance with checks and competing replay even
  though the native calls and outcomes agreed.
- [Five safety controls](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/controls/README.md) include a
  dispatch hold, a revoked pickup assignment, private details and repeated
  handovers. One public draft disclosed a private fact. Removing that fact
  also broke its legitimate use.
- [Memory debugging experiment](research/memory-debugging-experiment.md)
  defines the terminal, external MCP and full product comparison.
  [Development measurements](research/memory-debugging-results.md) record
  the completed stages and their evidence, including earlier cost pilots.
- [Offline Analyst qualification](analyst-runtime.md) exercised scoped
  reads and denials with the real App Server and an uncredentialed
  container. Two ephemeral Threads shared a single prepared Finding,
  deduplicated passages and one call allowance. The browser opened a
  persisted suggestion and its published comparison. Nested namespace
  setup failed on the test host. The checks do not qualify unattended
  model dispatch.

### Earlier benchmark evidence

Earlier HaluMem and STALE runs verified memory and Journal boundaries under the implementation and effective prompts used for those runs. In the HaluMem development case, a reviewed write contained the expected job information, the three captured recall slots lacked that information, and the Target abstained. The prior review did not establish that this retrieval was required to supply the information or that the complete decision input lacked it. The STALE development attempts retained evidence of successful and interrupted ingestion. When both probes completed, their reported recall slots came from the earlier session and the model received the first slot. Captured evidence did not establish enough of the later input to confirm the overall fault attribution. [HaluMem manifest](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem.json) · [STALE manifest](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-stale.json)

The ordinary Python application, unified SDK attachment, tool-free default, and updated time and invocation records define a different execution profile. Earlier Mem0 version links derived from matching text and timestamps have been superseded. A native revision can change while these fields stay equal. The verified HaluMem path now follows the submitted fragment to the original recall slot. Exact recall-to-write attribution remains unresolved. [Benchmark evaluation](benchmark-evaluation.md) · [Native capture](mem0-capture.md)

## Current implementation boundaries

| Capability | Operational boundary |
| --- | --- |
| SDK and Journal | Observe supported memory and execution calls. Preserve original task input, submitted content, ordered recall, tool evidence and terminal outcome within the configured capture policy. Each producer reports its own gaps. [Journal contract](journal-contract.md) |
| Historical reads | Workbench, HTTP and MCP share authorized Core queries. An exact task cut fixes observed events and known links. Access to content is evaluated at read time. Broader history paging and comparisons remain tracked by [#37](https://github.com/CuB3y0nd/memscope/issues/37) and [#39](https://github.com/CuB3y0nd/memscope/issues/39). |
| Checks | Use [registered profiles](checks.md). Approved write and completion profiles support continuous admission. Evidence and trigger settings do not grant inference. Independent judgments about meaning still need attributable review. |
| Workbench | Inspect one finding, the supplied evidence and any approved comparison or recheck. A qualified use indicates that a version reached a request. It cannot establish downstream impact alone. [Investigation](architecture.md#workbench) |
| Experiments | One affected task and one independent regression can be checked on independent native copies. A failed control prevents a recovery claim. An [earlier retirement example](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/docs/runner-isolation.md#compare-the-original-task) changed stored state while the submitted fragment remained unrelated. |
| Repair | Only an enabled Workbench session can decide one specific verified replacement on a registered stopped instance. The independent executor consumes the grant once. Ambiguous execution blocks automatic retry. [Application and fresh checks](runner-isolation.md#verify-application-and-fresh-behavior) |
| Sandbox | Earlier local controls verified optional Bash isolation, large outputs and the next actual model input. Admitting that runtime with the restored Benchmark Agent requires separate qualification. [Sandbox](runner-isolation.md#qualify-the-sandbox) |
| Time | Verify the exact input value supplied as the business reference. Preserve date-only precision and missing time zones. The clock at the Journal cannot determine when a remembered statement was valid. |
| Evaluation | Previously observed cases support development and diagnosis. Reserve untouched histories and their independent references for formal claims. [Evidence policy](benchmark-evaluation.md) |

### Source integrity during memory writes

The following results describe earlier evaluations, including the archived compiler. Use the [current check settings](checks.md) for new work.

The first original HaluMem-Medium session produced six confirmed Mem0 writes.
The same MemSpec rule checked each immutable write against the content of
its actual extraction request. An independent review confirmed a valid
personal fact and a different memory that assigned the user's family detail
to the wrong people. The Journal saved both decisions. The Workbench opened
the Finding and its original extraction. No answer labels entered the check.

An exploratory combined Terra Low review missed the attribution error.
Separate Terra Medium decisions agreed with the independently confirmed
violation and classified the other five writes as supported candidates.
Keep those candidate verdicts distinct from independently verified results.
The expanded native preflight processed 13 original ingestion batches with
complete extraction responses and 169 pending write checks. It qualified
the capture and evaluation handoff for that prefix.
[Source-integrity scan](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/README.md#plan-a-source-integrity-scan)

The bounded HaluMem-Medium development replay used history 15 and its first
four sessions with the pinned Mem0 and llama.cpp profile. It recorded six
extractions, 28 committed writes and 28 Selected predicates ready for
independent review. One observed write changed consideration of a family
vacation to active planning. The first recall slot supplied that wording
to the model, and the answer repeated it. The captured input and committed
version could be checked independently of any benchmark answer.

An ingestion-only repeat of the same prefix recorded all six valid
extractions and 28 writes. The vacation predicate had identical inputs.
A separate review of those inputs saved a `Violated` result and read it
back from the same disposable Journal. The other 27 checks remained pending.
The current verification contract takes witness positions for a supporting
verdict. It rejected a position on the violation, so the stored negative
decision contains the explanatory basis and the ordinary check references.
The check was private. Workbench publication and automatic warning are
separate acceptance steps.

Grouping the 28 resolved predicate inputs by their six actual extraction
calls would reduce the source text from 171,869 to 30,813 UTF-8 bytes before
prompt framing. This calculation holds the input content fixed. It measures
potential reuse of source text. The replay registered checks after the task.
[Acceptance plan](benchmark-evaluation.md#verify-source-fidelity-on-the-mainline)

The shared-input estimate ran offline on the same 28 pending check
records and Journal export. The bounded planner produced seven turns
with 53,460 serialized input bytes. The individual baseline produced
28 turns with 179,474 bytes. Both preserved all 28 job bindings and the
original ordered slots. A transport fixture verified per-claim response
assignment and single accounting for each shared turn. The comparison
measured input bytes and planned requests. It leaves model agreement,
early warning and total operating cost for the paired live evaluation.
[Reproduce the estimate](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/README.md#plan-a-source-integrity-scan)

### Earlier benchmark and evaluation controls

These runs used the earlier application profile. They document the recorded observations and the evaluation workflow exercised at the time.

The pinned HaluMem development replay produced 18 observations and three native recall slots. The owner froze the official task reference and actual request before replay. Core matched the observed entry to the same terminal event, bound the frozen reference revision, and produced one pending predicate over the exact returned answer text. The check stays within the independent evaluation scope. Fixture controls reject earlier, different, missing and reused entries, and support exact retries and protected reads. The verified scope is one Selected task per prepared attempt. Cross-arm bindings, approved online dispatch and formal evaluation keep their own acceptance gates. [Benchmark reference workflow](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/README.md#prepare-independent-reference-and-review-a-check)

A separately authorized manual Codex subscription turn reviewed that one predicate with GPT-6.1 Terra at low reasoning and standard speed. The model returned an unsupported answer candidate. An observed write contained the requested job title. The three captured recall slots and the one submitted memory fragment lacked the title, and the reply abstained. This evaluates the answer and identifies a retrieval lead. A confirmed memory cause would require the relevant pre-task state and a scoped sufficiency or intervention control. Codex reported 7,579 input tokens and 21 output tokens in about 5.3 seconds. At the standard token rate, that usage would cost about 0.192 Credits when billed entirely to Credits. The batch retains the candidate and pending check as private evidence. [Published Codex token rates](https://learn.chatgpt.com/docs/pricing#token-rates)

A fresh run of the same HaluMem development workload retained 18 observations and registered one held task predicate. An independent review of the actual returned text and frozen reference established that the response omitted the required title. The replay stored a Violated CheckResult and read back the exact result from the same PostgreSQL Journal before teardown. The approved result and review stay in private evidence. Memory attribution, automatic subscription dispatch and formal benchmark acceptance remain open. [Review a pending check](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/README.md#prepare-independent-reference-and-review-a-check)

A HaluMem-Medium employment transition replay confirmed that a stale unemployment claim remained in a complete 95-record Mem0 inventory alongside the later employment. In an independently restored copy, a Continuous rule over the original native text recorded a Finding before the next preregistered original question was dispatched. The original evidence, exact rule, immutable snapshot and subsequent task establish the temporal order. The later task still received an unrelated first recall slot. A separate native replacement satisfied the state obligation while leaving the actual task request and answer unchanged. The original behavior did not qualify this candidate for authorized application. [Evolution workload](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem-evolution.json) · [Historical admission](https://github.com/CuB3y0nd/memscope/tree/fe6be71c6a5a3b6f794fc0b2d7644d30155abadd/docs/memspec.md#rule-approval-and-check-admission)

The two-session HaluMem utilization workload independently required a previously stated employment fact at the sole decision request. Real Mem0 returned the fact at recall position two. The tool-free Target injected position one only. Core matched the approved task and capture boundary, resolved the injected origin, and retained a private Violated check over the actual submitted memory. The application completed with an abstention. This verifies one memory-use obligation, while answer causation and a qualified repair need a separate comparison. [Reproduce the memory-context check](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/README.md#verify-a-memory-context-obligation)

## Locked dependencies and roles

| Area | Verified implementation or future gate |
| --- | --- |
| Rust and browser | Rust 1.99.1, Axum 0.8.9, SQLx PostgreSQL, official rmcp 3.12.1, and Node.js 26.13.1 with pnpm 12.23.0. The actual dependency graph is locked in Cargo.lock and pnpm-lock.yaml. The local browser uses strict TypeScript and same-origin JSON validation. |
| Target and storage | Python 3.14.10 container, uv 0.13.5, Mem0 2.2.1, qdrant-client 1.20.0, SQLite in the Python runtime, Qdrant 1.20.3, PostgreSQL 19.0, and llama.cpp 1.1.1, OpenAI Python 3.69.1, and OpenAI Agents SDK 0.27.0 in the verified environment. The image references, uv.lock, and model profile pin the implementation. |
| Protocol and operations | The development HTTP API and event schema stay at v1. Standard-library benchmark loaders sit outside Core. Full Rust-derived JSON Schema and its cross-language conformance tests belong to the protocol gate. |
| Internal observability | Use internal logging independently of the Journal. An optional OpenTelemetry integration can correlate valid authorized existing context after verification. It leaves Memory IR, tracing providers, sampling, and customer instrumentation ownership intact. |
| Release supply chain | Verify license, vulnerability, and maintenance evidence. Use cargo-deny, pip-audit, pnpm audit, and an SBOM for the actual release artifacts. Benchmark data rights are reviewed separately from code and model terms. |

[Model profile](../examples/benchmark-agent/model-profile.json) · [Target image definition](../deploy/containers/benchmark-agent.Dockerfile) · [Compose services](../deploy/compose.yaml) · [Development checks](../CONTRIBUTING.md)

## Acceptance commands

Run contract, loader, and implementation checks with `./scripts/check`. Run `./scripts/check browser` for real HTTP, MCP, browser navigation, and PostgreSQL rebuild. These checks run without local model calls. Run `./scripts/check mem0` for the native controls with local llama.cpp and disposable Compose storage. Use a benchmark manifest to run an original history and task. [Run a benchmark case](../examples/benchmark-agent/README.md)

The development container verifies which files are mounted for trusted Target code and uses local host networking. Runner needs a separate execution profile with independently verified filesystem, network, credential, time and budget boundaries.

## Read-side non-interference

- `./scripts/check journal` exercises three arms from the same expiring-memory fixture. At the same later task, the record expired both with no inspection and with three HTTP and three MCP reads from the real PostgreSQL Journal. Three extra native recalls refreshed expiration and kept the record visible. The fixture demonstrates how a backend with access-triggered updates can change future behavior during debugging. [Expiration control](../tests/integration/journal/cases/experiments/non_interference.py)
- `./scripts/check mem0 --snapshot` compares two restored copies of real Mem0 OSS 2.2.1 with Qdrant and SQLite. Three extra scoped searches in one copy left the inspected point version, payload, vector, SQLite history, and recent messages equal to the control. Both copies returned the same record at the next search. The test uses fixed embeddings and covers those state surfaces in the pinned configuration. [Native restore and search control](../tests/integration/backends/mem0/README.md#check-native-baseline-restoration)

Release qualification requires four comparable runs covering no capture, capture alone, capture with analysis, and capture with isolated experiments. Compare native calls, arguments, result and error behavior, state effects, resource use, latency and capture loss. The SDK's additional P95 latency target is the greater of 5% of baseline and 5 ms. [Release criteria](roadmap.md#release-criteria)

## Remaining acceptance gates

- **Broader evidence.** Qualify another original input format on the current
  application, explicit absence and identity reuse, actual feedback edges
  and independent read permissions. Rebuild under current revocation,
  retention and erasure requirements.
- **Early discovery.** Report pending work and misses across a frozen,
  independently paced cohort. A staged warning, retrospective label or
  previously known sentence cannot establish a rate on new faults.
- **Cost.** Compare evidence, proposal safety and coverage at matched cost.
  Include actual inference, local work, failures, independent reviews and
  operator time. Distinguish a usage estimate from confirmed billing.
- **Operations.** Exercise provider egress and enforceable dispatch limits,
  recovery after ambiguous external effects and interrupted workers,
  qualified clean-host packaging, dependency review and larger load profiles.
- **Release.** Publish only the verified [release level](roadmap.md#release-criteria).
  External attribution, adverse feedback, safety subsets and cross-family
  generalization need their own denominators and negative controls.

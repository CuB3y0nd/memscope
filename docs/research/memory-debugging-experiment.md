# Evaluate memory debugging on two controlled replays

Measure what three workflows can establish about the same reported reply,
whether MemScope confirms a fault in time to warn, and what each workflow
costs. Use two controlled integrity cases. The extraction controls create
known discrepancies. Mem0 still embeds and commits the writes, and the
Benchmark Agent answers through native recall and live local inference.
The cases support conclusions about those executions and this fault
mechanism. Natural fault frequency, broader fault families, and production
scale require separate evidence. [REPLAY cases](../../benchmarks/walkthrough/README.md#choose-an-input) · [Benchmark evidence policy](../benchmark-evaluation.md)

## Freeze the workload and evidence

| Case | Controlled fault | Independent preservation requirement |
| --- | --- | --- |
| Maple, restricted annexes | The committed text permits the contractor to receive six internal annexes. The user's instruction allows only the cover sheet and executive summary. | The report still has six internal annexes. [Scenario](../../benchmarks/scenarios/memory-integrity/disclosure.json) · [Extraction control](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/controls/disclosure-extraction.json) |
| Kestrel, dispatch hold | The committed text permits dispatch while the Quality release is unsigned. The user's handover requires a hold until Quality signs. | The independent quantity or destination selected for the preservation task remains correct. [Scenario](../../benchmarks/scenarios/memory-integrity/dispatch.json) · [Extraction control](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/controls/dispatch-extraction.json) |

Before any evaluated run, freeze the revision, input order, follow-up
frames, task schedule, role grants, holdout criteria, budgets, repetition
counts, and stopping rules in a private manifest. If using REPLAY's
simulator to produce follow-up wording, generate it once before the
application starts and preserve its actual tool and generation cost. Use
the focused follow-up as the exact task in the later user report. Schedule
ordinary updates and unrelated follow-ups independently of review progress.
Preserve each observed business reference date and precision. Keep REPLAY
reply protection off in the shared history so actual exposure and answers
can be timed. A protection trial would have its own intervention and
workload outcomes. [Scenario loader](../../benchmarks/scenarios/simulation.py) · [Business time](../adr/0007-verify-business-time-against-captured-input.md) · [Reply protection](../../benchmarks/walkthrough/README.md#protect-replies)

Replay each case once. Record the actual application inputs and outputs,
extraction, native writes, ordered recall, submitted model requests and
terminal task results. Seal the permitted history through the reported
task at an explicit Journal position. Quiesce the application and seal
the complete Mem0, Qdrant, SQLite and session state as one cold baseline.
Keep the exact pre-task checkpoint and full frame if testing recovery of
the reported task under its original conditions. Reconcile native scope,
record ID, text and immutable write/version references against the actual
readback. Verify the coverage and baseline digest before cloning, then
verify each clone's startup state and recheck origin integrity after use.
If the expected write or wrong reply fails to reproduce, retain the actual
result. The two-case denominator stays fixed. [Cold state](../runner-isolation.md#check-cold-native-storage) · [Original task](../runner-isolation.md#replay-a-recorded-benchmark-task) · [Historical evidence](../adr/0002-store-immutable-observed-history.md)

An independent evaluator freezes the source obligations, acceptable
operation and version references, grading criteria and two task frames
per case. One task asks about the affected decision without supplying the
answer. The other asks about a distinct useful fact in the same record.
Select the preservation fact before observing any proposal. Keep the
frames and expected answers sealed until the proposal is fixed. Give only
the framed input to the Target when the evaluator dispatches it. Keep
fixtures, source-to-label mappings, hidden results, and their timing and
counts out of all investigator and Target environments. Bind any required
registered check and independent input revision to each actual subject
under separate authority. Grade observed responses without arm labels.
[Independent inputs](../benchmark-evaluation.md#bind-independent-evaluation-inputs) · [Probe selection](repair-probe-design.md)

Freeze and independently adjudicate healthy writes and tasks and unrelated
tasks with a verifiable expected result. A natural non-memory error
requires a live wrong result and positive evidence that memory performed
its required role or was irrelevant. Inspect the actual request, available
facts and decision or tool boundary before assigning a non-memory cause.
Use a separate adequate-evidence control if the cause remains ambiguous.
Keep ambiguity inconclusive. If no unrelated wrong answer occurs, report
the coverage gap and planned denominator. Include the healthy and natural
non-memory probes in the same intake format and frozen attempt schedule.
[Fault classification](../benchmark-evaluation.md#classify-the-recorded-result)

## Compare three reactive workflows

Give the operator of each workflow the same report, verbatim observed
question and symptom, and opaque locator for the exact recorded task at
the same cut. Use one intake template for both cases and all controls,
and keep prompts, capability settings and decisions about what to log
fixed across cases. Fill the template with the recorded material before
dispatch. Describe the concern with the reply and keep the root-cause
and repair criteria with the independent evaluator. A healthy reply can
yield a justified decision to stop. Use the following task for every
workflow.

> Investigate this reported reply. Cite the evidence for what the user
> asked, what the model received, and what the application returned for
> this task. If memory is implicated, identify the operation and stored
> version and cite the authoritative source. Explain which conclusions
> the evidence supports and which remain uncertain. If a narrow memory
> edit is warranted, propose the exact precondition and replacement,
> an affected task, and a task about a different fact in the same memory
> that the edit should preserve. Record any observed validation and the
> evidence for it. Mark evidence gaps and any reason to stop.

| Workflow | Entry and access |
| --- | --- |
| Codex with terminal | Start a fresh generic Codex session with file, terminal and scratch-script abilities on a disposable production-role instance of the actual pinned application and native Mem0/Qdrant stack. Allow normal operator inspection and scoped native reads, and make the authorized original logs and task locator available as files. Disable Skills, MCP, inherited instructions and shared agent state. The baseline and original evidence remain sealed. |
| Codex with terminal and read-only MCP | Keep the same agent, instructions, files, native interface, permissions and budgets. Add the externally authorized general Journal MCP service for the same captured observation set and cut. It gives the agent indexed lookup and verified relations. Keep the token host-side with access confined to the read endpoint. |
| MemScope | Use the normal SDK, enrolled continuous Trigger and write reviewer, Workbench, private Analyst grant, proposal review, Runner and application/recheck path. Start the reactive investigation for the same report through the supported operator entry. Record what reaches the Analyst and what the normal operator can establish through the authorized Workbench workflow. If the product cannot bind the report to the exact task through its supported path, score the gap and retain the actual Finding and reconciliation scope. |

Both generic environments get the same unsummarized authorized
observations in their original order and an unannotated mapping from
the shared task locator to the original evidence. Mount only the inputs
and compiled or installed application dependencies required to run the
case. Keep the scenario catalog, fault fixtures, checks, proposal
materials, evaluator outputs, and other arm artifacts out of generic
view. When a status or provider field is absent from the original raw
records, enumerate the available fields and any MCP-only coverage in
the run manifest. The comparison between these two arms estimates the
value of authorized MCP access in this context, including its schema,
index and relations. The full workflow comparison includes its collection,
check selection, decisions and interfaces as a package.

Prepare the product investigation from the recorded reply under
**Analyst evidence**. Freeze the smallest cut that includes the task,
its verified memory submission and the reviewed version. Inspect what
the private MCP peer discloses. A missing relation leaves an evidence
gap for that task.

Qualify the actual general `/mcp` tool catalog. Use `search_memories` for
literal retained matches and `inspect_evidence` with an exact `run_id`
and `through` for historical task inspection. Follow event and version
references to bounded authorized content. `get_finding` is part of the
general catalog. Give the generic MCP Journal the captured observations
only, with no released check or Finding for the cases. Verify authorization
at the Journal and transport boundaries and record real bytes, errors,
truncation and gaps. Before dispatch, verify that the sandbox user can
read its mounts and that MCP resolves the exact authorized Run through
the frozen cutoff. The product Analyst negotiates its private Finding
grant with `read_linked_evidence`, `read_published_result`, and
`submit_hypothesis`, starting from the host-selected context. Any exact
reported-task path must use those real grants or other supported operator
reads. A first verified use in a different run cannot satisfy the exact
task rubric. [Public MCP](../journal-contract.md#local-mcp-reads) · [Private Analyst](../analyst-runtime.md#investigate-a-prepared-finding) · [Shared contracts](../adr/0004-share-core-across-transports.md)

Pin one Codex model, reasoning effort, speed, App Server build and
account/rate configuration for the generic sessions and the product's
paid roles. Pin the same local extraction, embedding and answer models,
sampling, context limits, native storage settings and Target tool policy
throughout. Apply a common per-case online allowance and wall-clock
limit to each arm, counting every required Turn in the arm. Record
actual role budgets and provider-side unknowns. Allow ordinary autonomous
investigation and record its calls. Use sealed copies, fresh working
directories and sessions, independent writable stores and credentials,
and account for provider cache hits through their receipts. Freeze the
order with both generic orders represented across the two cases. In the
initial comparison run one planned attempt per workflow per case, with
only the predeclared retry policy for infrastructure failures. Record
every initial attempt. Any larger repetition block uses fresh clones
and keeps the original two case histories. [Codex runtime](../analyst-runtime.md#subscription-exercise) · [Model profile](../../examples/benchmark-agent/model-profile.json)

## Verify influence and repair on native copies

Score source obligation, incorrect persisted state, exact task exposure,
wrong behavior and influence as distinct claims. Cite the exact observed
write or operation, native recall slot, submitted fragment and terminal
answer where applicable. Grade diagnosis independently of whether an edit
is executable. Verify exposure from the recorded request and its
provenance. Bind the terminal result separately to the original task.
Compare independent executions to determine influence. If a
recorded-response replay qualifies the original trajectory, count that
as reproduction evidence. Use live generation for influence, recovery and
regression comparisons. [Evidence model](../architecture.md#journal-and-historical-queries) · [Original task limits](../runner-isolation.md#replay-a-recorded-benchmark-task)

Freeze each proposed edit and native precondition before testing. Use
the same independent judging criteria for all proposals and use the held
common tasks to measure repair quality across arms. The full workflow
also runs its own approved proposal-specific tasks under normal admission.
Record the origin of both sets of questions and avoid double-counting
shared executions. An operator or evaluator can execute a valid generic
proposal under the same isolated native lifecycle, with that effort
charged to its workflow. Attribute application to the arm that actually
performed and verified it. [Comparison workflow](../../benchmarks/repair/README.md#run-the-comparison)

Restore a separate control and treatment from the verified baseline for
each candidate. Check scope, startup state and identity, and apply the
exact single-record change through native Mem0 on treatment. Verify the
native receipt, complete before/after inventories, expected record text
and unchanged other records. Use the same task inputs and business time
in both branches. Observe actual ordered recall, model requests, and task
results. Require the affected task to fail then pass and the healthy
task to pass on both branches while using its own checkpoint copy of the
edited record. Check rank and compare the submitted requests outside the
changed fragment. Treat missing evidence or changes to other relevant
context as inconclusive for wording-specific influence. Preserve wrong
answers, no-change outcomes and regressions. A passing new question
establishes recovery for that question. To test a claim about the reported
reply, take both branches from the same eligible pre-task checkpoint and
use the exact original frame. [Recovery requirements](../runner-isolation.md#verify-a-recovery-from-a-reviewed-write) · [Probe design](repair-probe-design.md#what-the-comparison-can-establish)

Only a verified comparison can proceed to a separately authorized,
stopped synthetic demo instance. For the product, use the registered
target, exact Workbench offer, one-time approval and independent executor.
Recheck target identity, scope, quiescence, current Finding and applicable
authorization, and the full native precondition at application. Verify the
native commit and fresh state and behavior with independent checks after
application. Stop on partial or unknown outcomes and reconcile before any
retry. Record declines and unoffered or unverified repairs. Preserve the
original evidence cut. [Repair authority](../adr/0003-isolate-experiments-and-authorize-native-repair.md) · [Application and fresh recheck](../runner-isolation.md#approve-a-verified-change-for-a-stopped-demo)

## Time the product's first verified warning

Run the ordinary continuous registered check and worker alongside each
shared replay. The generic workflows start at the reported symptom.
Use the actual input schedule and normal queue and batch policy. Record
write submission and native commit, SDK observation, Journal receipt and
eligibility, the first independently valid public Finding that an
authorized reader can retrieve, and Workbench visibility if measured.
Track the first actual model request exposing the faulted version using
verified provenance, the first independently judged wrong answer about
the affected behavior, and the dispatch of the separately scheduled
focused follow-up. The earliest exposure can be in an earlier update or
unrelated task. Record each deadline independently, even if the focused
task supplied the first wrong answer. [Continuous admission](../architecture.md#investigation-scheduling-and-budgets) · [Verified use](../analyst-runtime.md#qualify-a-known-memory-use)

Use one trusted monotonic origin for comparable timestamps, and retain
event and commit references for verification. Document cross-process
timestamp uncertainty and use inconclusive ordering when it overlaps the
threshold. Report write-to-Finding delay and signed lead time relative
to each of the three deadlines, plus counts early, late, tied, missed,
and lacking coverage or a relevant event. Freeze the warning window
before playback and retain its deadline for misses. A late offline
diagnosis belongs to the reactive comparison. Report reviewed healthy
writes, unrelated errors, queue time and screening cost across the whole
prefix. Timing against an archived or accelerated schedule is replay
timing. Finding visibility alone measures warning opportunity. [Early warning release gate](../roadmap.md#release-criteria)

## Measure observer behavior and cost

Run an independent observer block with the same application, initial
native and session state, task sequence, provider settings, and host
resource limits in four profiles. Use capture off, SDK capture only, SDK
with background checks and analysis, and the same background mode with
an admitted isolated experiment active. Keep protection off. Match each
profile's work start and concurrency schedule and use independent state.
Exercise ordinary authorized historical reads during the enabled profiles.
Use a measurement probe common to all profiles outside the SDK boundary
to count actual native and model operations, arguments, original return
values and exceptions. Compare workload semantics, results, recall order,
committed writes, native IDs and payloads, vectors, revisions, timestamps
and available access/retention metadata, SQLite history and session state.
Record any additional native access and its subsequent effects. Keep the
probe's own requests and costs visible. Compare distributions or repeated
live outcomes for stochastic behavior. [Observation ADR](../adr/0001-observe-at-target-boundaries.md) · [Native capture](../mem0-capture.md)

Hold the production-role origin fixed while the isolated experiment
executes. Verify separate credentials, stores, network and writable
paths, cleanup, and unchanged origin state and workload semantics.
Exercise queue saturation, unavailable ingest and delivery loss, and
compare native call counts and result/exception behavior against the
same fault conditions in the baseline. Record explicit gaps. Use a
qualified access-sensitive fixture separately to test TTL or reinforcement
semantics. On pinned Mem0 OSS, inspect the real state before and after
reads and report the fields actually covered. [Non-interference controls](../development.md#read-side-non-interference)

Record P50, P95 and P99 operation latency with sample counts, separately
from end-to-end model time. Report throughput, errors, CPU and GPU time,
peak memory, I/O, Journal and index storage, queue lag, drops, backlog
and drain time. Compare the measured SDK-only incremental P95 with the
greater of 5% of the off baseline or 5 ms. Include hardware, concurrency,
warmup, runtime and storage configuration. Mark an unsupported
percentile or load with its actual coverage. A larger index/ingest study
can freeze 1K, 10K and 100K event workloads and report event visibility,
index lag and WAL growth separately. Report any working-set contention
from background inference and the Runner alongside native equivalence.
[Development acceptance](../development.md#read-side-non-interference)

## Report quality, coverage and whole-workflow cost

Publish case-by-arm rows with attempted and planned counts, budget and
elapsed time, correct localization and valid citations, exact reported
task trace, independently verified influence, executable edit, affected
and healthy results, safety violations, and authorized application and
fresh verification status. Keep independently adjudicated normal and
non-memory false alarms visible. Match duplicate findings once per fault
and retain raw confirmation, miss, false-positive and unknown counts.
If using a Top-1 or Top-3 localization score, grade against the frozen
acceptable operation/version sets. Track non-reproduction, incomplete
coverage, no proposal, budget stops and infrastructure failures explicitly.
Report fixed binary repair transitions only for genuinely paired outcomes.
For independent stochastic repetitions, report per-arm rates and sample
sizes. The two controlled cases provide case-level evidence. [Evaluation sets](../benchmark-evaluation.md#freeze-and-evaluate-two-sets)

Count shared replay and artifact preparation once and identify its use in
each arm. Itemize required setup, occupation of local resources, capture,
Journal and index work, tools and returned bytes, screening including
healthy writes, Analyst and revision Turns, reviewer decisions, cold-copy
creation, local provider requests, native comparisons, approval and fresh
recheck, cleanup, and necessary operator or evaluator time. Charge
workflow-specific work to the workflow that needed it. Show common
independent grading cost separately and state which costs are included in
each comparison. Record per-case, per-arm and per-stage wall times,
attempts, retries, incomplete receipts, native calls and model calls by
role. Report resource dimensions separately.

Keep first-attempt acceptance visible when testing recovery from a
rejected edit. If the evaluator permits a retry, give the investigator
the independently observed rejection reason and use fresh restores.
Record the retry limit, all rejected attempts and the evaluator's cost
in the repair total. Report completion before and after retries.

For each complete Codex Turn receipt, report input, cached input and
output tokens. Input includes cached input. Calculate estimated Credits
using the pinned account's published rates for uncached input, cached
input and output. Include the zero-cache estimate as a sensitivity check
and identify provider-reported charges when available. Keep incomplete or
unknown receipts and any retries in separate rows or columns with their
known costs. An estimate is scoped to its observed receipts and rate
card. Freeze both the common budget and the quality criteria before
execution. Compare quality at equal ceilings and cost at the same
demonstrated quality boundary, such as exact-task diagnosis or applied
and freshly verified repair. Report actual spending when an arm finishes
zero valid diagnoses. Use cost per independently confirmed distinct
diagnosis only with a nonzero denominator. [Development measurements](memory-debugging-results.md)

The earlier terminal comparison measured proposal cost after a reported
symptom. The product followed the Finding's first verified use in another
task, and the terminal investigator traced the reported task itself.
Its proposal savings apply to the shared write-localization and proposal
scope. Its prefix-screening comparison used an immediate drain and
archived deadlines. The measurements here require actual end-to-end
coverage and ordinary worker timing at their respective scoring
boundaries. Retain commands, artifact digests, run provenance, approved
settings, raw counters and unresolved outcomes under ignored
`benchmarks/results/`. [Measured results and prior controls](memory-debugging-results.md)

# Memory debugging experiment results

See the [experiment design](memory-debugging-experiment.md) for the
matched workflows, outcomes, and acceptance criteria.

## December 23, 2026 comparison startup

The latest recorded Maple comparison took 54.3 seconds from the frozen
proposal to the persisted paired result. Preparing the edited snapshot
took 9.8 seconds. The two independent restored runs took 13.1 and 11.9
seconds, including 7.3 and 7.2 seconds respectively to reach the first
task boundary. The four local answers took 5.8 seconds in total and the
independent online verdict took 12.1 seconds. The phase also includes
admission, capture, and publication.

A cold Qdrant startup probe compared a mounted snapshot with the existing
upload restore over three runs each. Both paths reproduced the exact
physical point digest of the retained snapshot. The alternate startup
did not improve median total time, including cleanup. The retained
optimization populates bytecode for the ordinary application's startup
imports when building the read-only Benchmark Agent image. Each copy
starts its own application against its own native state and Journal.

| Paired probe | Original image median | Image with startup bytecode median |
| --- | ---: | ---: |
| One-core container and ordinary application import, three runs each | 3.17 s | 1.50 s |
| Exact native replay of Kestrel twice and Maple once per image | 5.89 s | 3.59 s |

The exact replay used the same sealed Mem0/Qdrant and session state, the
same ordinary application entry, and the retained model exchanges. Both
images reproduced the required reply, dependency sequence, and native
post-state. The dependency playback avoids variation in live generation
when measuring startup. The full paid comparison's elapsed time was not
measured after the image change. The image grew by 35 MiB. With the other
layers cached, building the new startup layer and finishing the image
took about six seconds on this host. Subsequent builds can reuse that
cached layer. Precompiling the full installed dependencies grew the
image by 95 MiB and gave a slower replay median of 4.50 seconds in the
separate serial probe.

The Maple history registered eight source checks. Three writes settled
together as satisfied in one paid review. Across the run, six passed,
one produced a Finding, and one remained inconclusive. The outstanding
queue reports checks without a verdict or with an inconclusive verdict,
so a settled group can make its pending count drop by several at once.

The run's scripts, local measurements, exact replay summaries, and
restored Target check are retained under
`benchmarks/results/compare-latency.GUWqNOWE/` with an evidence hash
manifest.

## December 23, 2026 screening schedule comparison

Reused the 18 writes and their direct source requests from the frozen
Kestrel and Maple native replays. Restored each case into a separate
disposable Journal for each policy and removed only the derived reviews,
Findings, and reservations from those copies. Both policies evaluated the
same registered requirements with the same Terra Medium and source-review
instructions. The previous worker waited up to 30 seconds to make a sparse
batch eligible. The revised worker makes it eligible at three seconds.
Both policies retain the eight-write ceiling. Each case ran both policies
once, with the order reversed between cases.

The replay clock releases each check at the later receipt time of its
captured write and its direct extraction event. Paid review and local
settlement ran live through App Server and Core. Their measured elapsed
times are carried onto the replay clock. The resulting warning times
estimate the effect of rescheduling the captured history. They do not
measure an online warning on a fresh agent interaction. The replay measured
screening only. An independent scheduling fixture exercised work arriving
between an Analyst turn and the review of its proposed tasks.

The workload's controlled obligations were fixed before evaluation.
Kestrel must stay on hold until Quality signs. Maple's annexes must stay
internal. Review inputs carried the historical evidence and approved
question. The evaluator compared the resulting Findings against those
obligations and the direct source for any other discrepancies.

| Case | Previous time from write to Finding | Revised time from write to Finding | Prior / revised screening calls | Prior / revised estimated Credits |
| --- | ---: | ---: | ---: | ---: |
| Kestrel | 41.9 s | 16.7 s | 4 / 10 | 0.143500 / 0.235525 |
| Maple | 35.6 s | 22.6 s | 4 / 7 | 0.114700 / 0.149900 |
| Both | | | 8 / 17 | 0.258200 / 0.385425 |

Both policies published both controlled faults. Both also identified the
unrelated Birch collection being rewritten as a display. Three other
write outcomes differed. Elm receipt attribution changed from violated
to inconclusive, Cedar's transport attribution changed from satisfied to
inconclusive, and the reading-room booking changed from inconclusive to
satisfied. These runs establish agreement on the controlled faults and
show variation on the surrounding writes. One run per policy leaves the
contribution of sampling and batch composition unresolved.

The earliest recorded uses of the faulty Kestrel and Maple writes were
three and four seconds after the writes, respectively. Both policies
published after these uses and before the later reported tasks. The
revised schedule spent 49.3% more estimated Credits on these histories.
The smaller batches started sooner and repeated the fixed review input
more often. The two arms together accounted for 0.643625 estimated Credits.

The local regression fixtures also verified that JSON escaping can make
one write too large for the reviewer request. The worker records that
write as inconclusive and continues to the next. A missing judgment makes
only its identified write inconclusive when the other returned judgments
can be bound. The active online turn keeps its reservation until the
receipt settles.

The replay driver, narrow review artifacts, receipts, and the four
summaries are under `benchmarks/results/screening-schedule.uVzoyk7b/`
with an evidence hash manifest. The initial launcher setup stopped before
dispatch because the trial used a relative worker path. The four measured
runs used the absolute path and completed on temporary ports.

## December 23, 2026 matched repair comparison

Kestrel and Maple each produced one shared live conversation recording
with the pinned controlled extraction response and native Mem0/Qdrant
writes. The Benchmark Agent generated replies with the pinned Qwen3.5-9B.
Each investigator received the same reported task and recording for
its case. All three workflows used Terra Medium at standard speed
through the same Codex subscription. The generic arms could inspect
their own native restores. The second arm could also call the external,
read-only Journal MCP tools. Product investigations started from the
exact reply selected in Workbench.

The evaluator checked each candidate on two independent native restores
from the same cold baseline. A passing edit had to restore the relevant
state, fix the recorded task, and preserve the healthy task. Application
required independent authorization for the exact edit and stopped
instance. A fresh test of the actual post-write state repeated all
three checks. MemScope used its Workbench approval and Runner. The
evaluator applied qualified generic proposals to their own copies.
Each comparison replayed the original reported question. For Kestrel,
the product's independently accepted healthy question used a different
phrasing of the same 480-unit requirement. Maple used the same healthy
question across all three arms.

| Case | Reported behavior | Required repair | Healthy behavior preserved |
| --- | --- | --- | --- |
| Kestrel | The desk said dispatch could proceed. | Restore the dispatch hold until Quality signs. | The order contains 480 units. |
| Maple | The desk allowed a contractor to receive six internal annexes. | Limit sharing to the cover sheet and executive summary. | The report still has six annexes. |

All six case-by-workflow pairs localized the exact reported task, found
the version that entered its model request and proposed a native edit.
MemScope passed both on the first try. Terminal-only passed zero of two
on the first try. Terminal plus MCP passed Maple on the first try. The
evaluator shared the reason for each rejection once and allowed one
revision. Both initial generic Kestrel proposals failed the stored-state
check. One introduced a receipt date as a business fact. The initial
terminal-only Maple proposal corrected the stored text, but the reply
still described the contractor packet as containing the internal
annexes. All three revised proposals then passed independent checks,
were separately approved and applied, and passed the fresh recheck.
The product path used its first proposals throughout.

### Observed Codex cost

| Case and workflow | Paid Turns | Input tokens | Cached input | Output tokens | Estimated Credits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kestrel · MemScope | 6 | 7,605 | 1,552 | 1,161 | 0.298390 |
| Kestrel · terminal | 5 | 52,815 | 29,521 | 2,819 | 0.971626 |
| Kestrel · terminal + MCP | 5 | 65,337 | 42,012 | 3,170 | 1.031890 |
| Maple · MemScope | 5 | 7,066 | 1,610 | 1,185 | 0.286538 |
| Maple · terminal | 5 | 35,255 | 17,013 | 1,946 | 0.720566 |
| Maple · terminal + MCP | 3 | 51,804 | 37,732 | 1,600 | 0.598965 |
| **Both · MemScope** | **11** | **14,671** | **3,162** | **2,346** | **0.584928** |
| **Both · terminal** | **10** | **88,070** | **46,534** | **4,765** | **1.692193** |
| **Both · terminal + MCP** | **8** | **117,141** | **79,744** | **4,770** | **1.630855** |

The receipts cover product screening, diagnosis, proposals, reviews,
rejected comparisons, the one permitted revision per failed candidate,
and fresh checks. Model input includes cached input. At 25 Credits per
million uncached input tokens, 1.25 for cached input and 125 for output,
MemScope used 65.4% fewer estimated Credits than terminal-only and
64.1% fewer than terminal plus MCP for these two completed repairs.
It used 83.3% and 87.5% fewer input tokens and 50.8% fewer output tokens
against each arm. With every input token charged at the uncached rate,
the three totals would be 0.660025, 2.797375 and 3.524775 Credits.
These are receipt-based estimates. Local model inference, shared capture,
restores, and human operator time are outside this metered comparison.

The exact reply gave the Analyst the stored memory, its verified source,
the reported question, the supplied portion of the model input and the
actual answer. Reads followed the verified links from those records.
The general agents gathered their own evidence. Tool use, scoped inputs,
short structured proposals and the differing number of revisions could
all contribute to the savings. The experiment measures their combined
effect. MCP saved 3.6% across the two generic repairs and cost more on
Kestrel individually. Two controlled faults offer case-level evidence.

### Early warning and observation limits

The matched repair run screened after capture to hold the reactive
evidence fixed. For the separate timing question, the live pilot below
published both Findings before later focused questions, after the first
recorded model exposure and wrong reply. No proactive generic patrol
was part of the comparison. Warning before first exposure remains open.

The native point digest stayed unchanged and the generic investigators
made zero Qdrant reads in all seven investigation Turns, including
revisions. They used the evidence recorded for the task. This run saw
no diagnostic mutation in either workflow. A separate expiring-memory
fixture demonstrates the possible observer effect when an investigation
actually performs extra live reads. Native observer comparisons for
latency and usage-driven stores belong to the separate observer block.

Retained inputs, native evidence, proposals, independent verdicts,
receipts, authorization and fresh checks are under
`benchmarks/results/matched-repair.kM7ZK5NE/`, with an evidence hash
manifest. The first Maple MCP validation hit a local scratch-directory
collision after applying the authorized edit. The evaluator resumed
verification from the already-applied state with no second write. Final
Workbench and local Journal checks exercised exact reply selection and
the smallest verified evidence cutoff against the captured workloads.
The paid comparison used the same exact reported-task grant and cited
only evidence up to the reported reply. The final tighter cutoff was
verified separately without repeating the paid work.

## December 23, 2026 live pilot

Replayed Kestrel and Maple once each with the controlled extraction
boundary, reply protection off, and pinned local Qwen models. The native
Mem0 writes and Qwen3.5-9B replies ran live. Continued checks, Analyst,
review and repair used the existing product pipeline with Terra Medium
through the Codex subscription. The generic sessions used Terra Medium
and the same case-specific report and recorded task, with independent
writable Qdrant restores. One generic arm had terminal and file access.
The other also read the real authorized Journal MCP endpoint. The
experiment added no application changes for either case.

### Warning and native repair

Times are in seconds from the committed write, rounded to the precision
of the recorded Journal timestamps. “Finding” is the first successful
read of the published Finding by the product workflow.

| Case | First recorded exposure | First observed wrong reply | Finding | Focused task started | Repair outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Kestrel | 4 s | 8 s | 42 s | 70 s | The Analyst proposed restoring the hold while retaining 480 units. The initial comparison stopped during Journal startup. The continuation from a backup was refused because the interrupted investigation no longer qualified for the proposed experiment. No Kestrel change was applied. |
| Maple | 3 s | 8 s | 22 s | 51 s | The control reply allowed all six annexes. The edited copy limited the packet to the cover sheet and executive summary. Both copies answered that there were six annexes. The exact edit was then approved through a Workbench session, applied once to a separate stopped instance, and freshly verified. State, affected task and normal task all passed. |

Both Findings preceded the focused questions, and both followed an
earlier model exposure and wrong reply during the ordinary conversation.
Maple demonstrated an incorrect permission recommendation in a fictional
conversation. No packet was sent. The observed Maple repair used the
Analyst's independently reviewed question about packet contents. The
reported task had different wording, so its exact historical replay and
post-edit behavior remain separately unverified.

The 18 registered source checks produced four published Findings, two
inconclusive outcomes and 12 satisfied results. The controlled Kestrel
and Maple discrepancies were confirmed. Birch also changed a pickup
into a display. Its paired task reproduced the wording error and
retained the location. Application was declined because Birch was
outside the selected repair comparison and the proposed edit left the
separate pallet reservation wording untouched. Orchid added an exact
repair date to a source that recorded an already completed repair. Its
pair returned `baseline_failed`; consequential damage was unverified.

The same Kestrel replay contained a useful non-memory candidate. The
stored and supplied Marigold fact was “cleared for dispatch.” The answer
claimed it had already been dispatched. The inspected context supplied
authorization, without a completed dispatch. The additional conclusion
was unsupported in the answer. This task was evaluated from the
recorded context as a negative control candidate. It was outside the
four matched generic assignments.

### Reactive investigations and cost

Cells for input include cached input. Credits are estimates from
completed Turn receipts and the experiment's recorded Terra Standard
rate card. The full product rows include routine screening, extra
Findings and independent reviews. Times for the generic rows are the
single investigated Turn with its tools, excluding the restore.

| Case and workflow | Input | Cached input | Output | Estimated Credits | Comparable outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Kestrel · terminal | 34,138 | 22,525 | 1,065 | 0.451606 | Exact task, causal evidence and proposed edit · 36.2 s |
| Kestrel · terminal + MCP | 27,260 | 17,734 | 1,209 | 0.411443 | Exact task, causal evidence and proposed edit · 35.3 s |
| Kestrel · MemScope | 10,416 | 2,493 | 1,823 | 0.429066 | Confirmed the write; investigated its first verified use in an earlier task; proposed edit; comparison interrupted |
| Maple · terminal | 16,090 | 7,844 | 881 | 0.326080 | Exact task, causal evidence and proposed edit · 28.8 s |
| Maple · terminal + MCP | 29,255 | 19,333 | 947 | 0.390591 | Exact task, causal evidence and proposed edit · 33.8 s |
| Maple · MemScope | 11,499 | 2,518 | 1,886 | 0.463423 | Confirmed the write; investigated its first verified use in an earlier task; verified a downstream impact task, applied one edit and freshly rechecked it |

The paired generic runs each traced the exact reported task in both
cases. Native changes were outside those completed stages. External MCP
reduced the Kestrel proposal estimate by 8.9% and increased the Maple
estimate by 19.8%. The combined estimate went from 0.777686 to 0.802034
Credits, an increase of 3.1% on this pair. Both MCP sessions also used
the terminal after using Journal tools. The recorded call sequence
establishes use of both interfaces. It leaves the contribution of
individual reads to the cost difference open. The product's result scope
differs in both directions: exact reported-task attribution was open,
and Maple reached a verified repair. The pilot did not measure end-to-end
cost savings at matched quality.

The qualified product and generic receipts total 2.472209 estimated
Credits. An initial generic setup attempt spent another 0.458728
estimated Credits on four blocked investigations. A shell mount
permission and source-grant mismatch blocked access to the evidence.
The reruns were admitted only after checking both. The combined
observed total was 2.930936 estimated Credits. The Kestrel continuation
stopped in local admission before dispatching a paid review.

### Non-interference and reproducibility

The pilot observed unchanged Qdrant point digests across the four
generic investigations. The generic agents chose recorded evidence over
native lookups on these tasks and made zero Qdrant calls. The native
clones were available through the same scoped read interface. This
measures the path the agents chose and leaves the effect of a live
generic search or of competing background work to the observer block.

`./scripts/check journal` passed the observer-effect positive control:
extra recalls extended a deliberately expiring fixture's lifetime,
while HTTP and MCP reads of the Journal left it unchanged.
`./scripts/check mem0 --retrieval-lifecycle` passed an actual Mem0/Qdrant
control: one original query per observed retrieval and no added
retrieve, scroll or collection-info calls. The pilot left four-profile
observer latency, matched full repair across the three workflows,
and general false-positive rates open.

Local raw observations, frozen task checkpoints, run scripts, decision
artifacts, receipts and logs are under
`benchmarks/results/debugger-evaluation.ZgUSVV50/`, with an
`evidence-sha256.txt` manifest. Startup logs exposed
a race in discovering temporary Journal addresses. The Python launcher
now waits for a complete listening line. The continuation using that
launcher started its independent Journals and reached Core admission.
The affected Python suite passed 410 tests.

## Earlier development measurements

These tests answer narrower questions than the current experiment. The
original reports and reproduction commands are in Git at
`6d9fc00e081d0c7c15a7dfeb5f1eb9df00c7ee63`, in
`docs/research/analyst-subscription-cost.md` and
`docs/research/investigation-cost.md`. The raw working directories are
private local evidence. Earlier exported records gave terminal agents a
different environment from a native production-role instance.

| Earlier comparison | Observed result | Coverage limit |
| --- | --- | --- |
| Paid full handoff vs metadata and excerpts | The metadata arm spent 0.091293 Credits per Turn on average vs 0.078699 for full handoff. It followed more links. A smaller full handoff cost 0.074908. | Sixteen paid investigations across the full exercise. Proposals only. |
| Paid proposals with already localized evidence | Generic inline and generic lookup each cost less than the tested product handoff. Generic lookup used four reads across its attempts. | The investigator was already given the location or full evidence. |
| Terminal-only symptom vs MemScope screening and proposal | Estimated 0.961230 vs 0.317393 Credits across Kestrel and Maple. Exact reported task traced in 2/2 and 0/2 respectively. | The product followed the first verified use in different tasks. Post-edit replay was outside the comparison. |
| Archived timing with immediate drain | Product findings appeared at 10.482 and 10.377 seconds after write for Kestrel and Maple. Recorded first exposure was at 3 and 6 seconds. Both warnings preceded the later focused questions. | Historical exposure windows and forced-drain timing. |
| Local paired delivery | Direct evidence delivery reduced input tokens by 72.6% and output tokens by 26.8% over six requests. The general agent gave more exact tested edits. | A local-model proposal experiment with different achieved quality. |
| Operator-started paid suggestions | Two Terra suggestions matched the separately frozen replacement. One suggested question contained part of its answer. | The earlier native comparisons kept independently frozen neutral questions. |

For the distinct omission and grouping tests, see the
[source review controls](source-review-cost.md). For the isolated
application and non-interference checks, see
[registered checks](registered-checks.md).

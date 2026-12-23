# Memory debugging experiment results

See the [experiment design](memory-debugging-experiment.md) for the
matched workflows, outcomes, and acceptance criteria.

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
differs in both directions: exact reported-task attribution remains
open, and Maple reached a verified repair. End-to-end cost savings at
matched quality therefore remain unmeasured.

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
retrieve, scroll or collection-info calls. Four-profile observer
latency, matched full repair across the three workflows, and general
false-positive rates remain open.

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

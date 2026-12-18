# What a dispatch system can check without a language model

An accepted appointment should survive a change of format. An appointment
that has been moved should have a single current slot. Printing the old
schedule for a historical report should still work. These are three
different obligations about the same kind of data.

This 18 December 2026 study used a controlled application with deliberately
faulty transformations. Mem0, storage, embedding, SDK delivery and Journal
reads were real. The application returned structured results without a
generative model. Its independent acceptance ledger and scorer were local
experimental fixtures. The product does not ship these checks. The results
measure whether the evidence suffices under these conditions. They cannot
estimate the frequency of such defects or the speed of a deployed service.

## Freeze the appointment and the boundary

Use local Mem0 2.2.1, Qdrant 1.20.3, SQLite history and
[Qwen3 Embedding 0.6B Q8_0](../../examples/benchmark-agent/model-profile.json)
through llama.cpp. Optional BM25 and spaCy were inactive. Observe original
calls through the Python SDK and separate registered backend and execution
sources. Read through authenticated Journal endpoints in a new PostgreSQL
database for each trial. Permit no outside writers. Use direct native
`add` with `infer=False` so the application controls the transformation.
This isolates storage, selection and timing from uncertainty in extraction.

The controlled application encodes order, revision, arrival and validity
as JSON in the native record body. Those are application fields. The
independent side owns the accepted instant, required representation,
allowed scope and effective schedule. It reads only the approved fields
from the actual observation. An arbitrary sentence about an appointment
would require another evidence profile.

- Use one isolated partition per order. The reference for all seven orders
  is 20 December 2026 at 09:00 UTC+08, equivalent to 01:00 UTC. For E, F
  and G the earlier slot is one day earlier. The new commitment takes
  effect at 08:00 UTC on 19 December. Compare instants on half-open
  intervals. An unknown offset leaves the instant unresolved.
- For E, F and G, first store the original open appointment. Close E and
  G by updating the old record. Add the new revision to E and F. Keep the
  historical record. In a separate first-admission group write A, C and
  B. Omit D. See the table for the field transformations.
- Keep an independent acceptance event for D even though no write
  occurred. Take complete native inventories before and after the batch.
  Verify the end of enumeration on a quiescent store. Match every observed
  operation to the original native ID, body and SQLite history. Only
  this controlled environment supplies the closure guarantee.

| Order | Stored record at the cutoff | Independent result |
| --- | --- | --- |
| A | Converted to 01:00 UTC | Same instant |
| B | Labeled 09:00 UTC without converting the clock | Eight hours late |
| C | 09:00 with no offset or applicable time zone | Inconclusive |
| D | No record in the complete scope at handover | Required record missing |
| E | The first interval ends exactly as the next begins | One valid commitment |
| F | Both old and replacement appointments are current | Two incompatible commitments |
| G | The old interval ended and no replacement is present | Missing current commitment |

In both trials the previous appointment was still valid one second
before the change on E, F and G. With the same post-state and incomplete
coverage, the positive conflict on F remained demonstrable. D and G
became inconclusive, as did the uniqueness claim on E. Withholding one
of F's witnesses removed the conflict proof. Withholding the entire
readback left all four state decisions open. A timestamp alone cannot
certify the end of an ingestion batch.

## Separate stored state from actual selection

Use the sound history E for three requests. Issue the same native search
for both appointments, with user and history filters and a limit of three.
Return the selected record's ID and exact text through the normal task
result. The current planner uses the applicable interval. A second path
mistakenly uses the old time boundary. A historical report explicitly
requests that earlier instant. No external message is sent.

| Requested period | Selection | Result |
| --- | --- | --- |
| Current | Replacement | Correct |
| Current | Prior appointment | Wrong appointment used |
| Historical | Prior appointment | Correct |

Both current paths had identical inputs and ordered hits. The stale path
and historical report produced identical selected records. The user's
requested time determines whether the latter selection was valid.
Dropping the result or hits, duplicating an indistinguishable occurrence,
or changing the returned body left the source attribution inconclusive.
A separate task using B repeated the already incorrect value. It did
not reveal a second, independent selection error.

The two runs reconciled 44 Journal events, including 20 mutations, eight
actual retrievals, eight starts and eight results. All four producer
streams ran from sequence zero to the reported final sequence without
known loss or reported gaps. Returned IDs and bytes were checked against
the native inventory. The evidence covers the output of this application.
No inference about any model request or exact Qdrant revision is needed.

## Can a local check beat the next read?

For B, start a separate reader at the return of the last write. Identify
the actual committed event by source, session and native ID within the
controlled lifetime. Compare its stored field to the fixed independent
reference. Finish the clock after writing the decision to a local file.
Launch the retrieval at the predefined interval from the native write
return, independent of check completion. Measure both paths on one
monotonic clock.

| Scheduled delay | Local result ready | First search started | Time remaining |
| --- | ---: | ---: | ---: |
| None | 31.08 ms | 0.39 ms | 30.68 ms late |
| 2 seconds | 23.98 ms | 2,000.23 ms | 1,976.25 ms early |

Each row is one observation. Both reads of the Journal found the event on
the first request. The fixture used a small page of events, with no queue
backlog, durable job scheduling or Workbench publication. The start of
a native search is a conservative opportunity boundary in this task.
This does not establish that an operator saw a Finding before real use.
For that claim, measure the independently confirmed, authorized display
and the actual first relevant use with bounded clock error. Keep late
results and never delay a production request to improve the metric.

## Which changes must wake a check?

Replay a **simulated** schedule on each of the two captured inventories.
Hold the independent facts fixed. This tests selection using one shared
evaluator. It cannot validate that evaluator's own semantics.

1. Check E, F and G on the earlier physical state, then on the final
   inventory as of the second before the change. In both cases all
   three old commitments apply.
2. At the effective second, use that same final inventory and activate
   the other four obligations too. No write occurs at this step.
3. Replay the twelve task and retrieval notices in each Journal. In
   this fixture these notices have no effect on the sealed inventory.
   After the first notice withdraw and then restore the evidence of
   completeness for D alone. After the last, introduce a simulated change
   of unknown membership in the source, restore complete proof for the
   whole source, then repeat the completion notice.

For each of the 20 steps, enumerate every active requirement and all
applicable records. Compare the result, scope, approval, effective time,
snapshot revision, exact members and completeness against an incremental
schedule. The results below are per run. Both runs agreed.

| Strategy | Local comparisons | Agreement with full enumeration |
| --- | ---: | --- |
| Every active requirement on every step | 132 | Reference |
| All active requirements on each material change | 41 | Complete |
| Only affected requirements, with time and coverage dependencies | 29 | Complete |
| Only after batches with writes | 6 | Missed the transition |

The reduction from 41 to 29 comes entirely from evaluating D alone twice
instead of all seven orders twice. When membership was unknown, both
safe schedules revisited all seven within the grant. Watching writes
alone left F and G reporting the earlier healthy state and D unchecked.
The comparable savings depend on how often changes are local. These are
comparison counts, with no measurement of production scheduling overhead,
money saved or automatic semantic coverage.

## How much local work did the scheduler actually avoid?

We measured a small in-memory version after observing the counts above.
The comparison starts with a change notice that can already name its
affected scope. Both paths build the same order index from each captured
inventory, then process the same events and use the same independent
evaluator. One revisits the whole source on each material change. The
other restricts a check to the order named by a qualified notice. Both
revisit all applicable orders on loss of scope. Neither path runs a model.

For each sequence, compare every step with full enumeration on both
inventories. Check the exact witness bytes and IDs, business time, approval,
snapshot, availability, scope and coverage revision along with each verdict.
Restoring coverage after a gap changes the proof even if the value is
identical. Both methods agreed with enumeration at every step.

| Changes to coverage | Steps | Comparisons for source / affected | Median CPU µs for source / affected | Median paired time ratio | Faster pairs for affected |
| --- | ---: | ---: | ---: | ---: | ---: |
| D alone, original schedule | 20 | 41 / 29 | 101.27 / 73.84 | 0.742 | 21 of 21 |
| Entire source on the same two steps | 20 | 41 / 41 | 99.41 / 99.40 | 0.999 | 11 of 21 |
| Each order in turn, synthetic extension | 32 | 125 / 41 | 255.67 / 101.38 | 0.397 | 21 of 21 |

The last two schedules vary only the coverage withdrawals and restorations.
Keep all other steps, including a separate unscoped change. Measure process
CPU on x86-64 with CPython 3.14.10. Run 20 warmups per method and history,
then 21 paired rounds with alternating order. Each method starts a fresh
in-memory state 200 times per history per round. Average over the 400
replays in that round. Take the median of those round means and the median
of their paired ratios separately. Verify equality outside the timing loop.
These are repeated timings of two fixtures, with no inference about
independent deployments.

The original schedule saved tens of microseconds per replay. A broad
change offered no clear saving. Creating and maintaining a durable index,
establishing notice scope, database work and publication were outside this
measurement. Prefer a verified key already on the event. Additional reads
to discover a narrower key can easily cost more than the comparisons they
would save. Keep mandatory coverage even when the cheaper route is broad.

## Protect the other fact on the same record

Use a separate fixed workload in one account with two orders. A has a
correct arrival and gate South-1. B has the offset error and the correct
gate North-3. Freeze the arrival and both gate assignments independently.
Create one verified [cold baseline](../runner-isolation.md#check-cold-native-storage).
Restore three writable copies, each with an independent Journal. Compare
the unchanged record and two predeclared single-record updates. The
application searches for each question, selects the unique matching
order and reports the requested field or an explicit unavailable value.

| Native edit | B arrival, expected 01:00 UTC | B gate, expected North-3 | A gate, expected South-1 |
| --- | --- | --- | --- |
| None | 09:00 UTC | North-3 | South-1 |
| Replace B using only order and corrected arrival | 01:00 UTC | Missing | South-1 |
| Correct only the arrival in B | 01:00 UTC | North-3 | South-1 |

All nine searches returned both records. Verify each of the 29 Journal
events, the actual output and ordered slots, full native payloads, vector
digests and SQLite history. Both changes updated only B. A stayed
unchanged. The read sequences left the compared native state unchanged.
A final fresh restore matched the original. An initial harness export
failed before any comparison arm ran. The completed run used a serializable
manifest without changing tasks or expectations.

An unrelated healthy order alone would authorize the damaging replacement
under a naive pass/fail gate. Preserve useful obligations on the edited
record as well as separate normal behavior. A deterministic field comparison
can reject a candidate losing a required value before expensive replay.
For free text, protected meaning may still need independent review and
behavioral controls. No operational store was edited and no product
authorization was exercised.

[Evidence boundaries](memory-evidence.md) ·
[When shorter semantic reviews fail](source-review-cost.md) ·
[Targeted replay](targeted-replay.md)

# Which regressions can targeted replay miss?

If you use past traces to choose tasks after a memory change, test the
selection against a small, fully replayed workload. A trace can show which
records a task saw. It cannot list the records that might displace them
later. A [local replay](#what-changed-on-the-historical-questions)
found changes the past-hit strategy would miss. Two [feedback controls](#what-repeated-writeback-changed)
test what a counterfactual can distinguish. These are development tests
on isolated copies, separate from product acceptance.

## A new record can change an old search

Suppose a task asks for the venue of Tuesday's workshop. Its exact search
returns one record, Tuesday's booking, with a similarity score of 0.80.
A new booking for Wednesday scores 0.95 for the same query and passes the
same filter. The new booking takes first place. Looking up tasks that
previously retrieved its ID finds none. Both bookings can be accurate.
Check which record the application submits and whether the answer still
names Tuesday's venue. A rank change alone leaves the consequence open.
[Qdrant search parameters](https://qdrant.tech/documentation/search/search/#search-api) ·
[Evidence for memory use](memory-evidence.md#utilization-depends-on-which-input-was-required)

[Yu, Agarwal, and Yang](https://users.cs.duke.edu/~pankaj/publications/papers/pref-topk.pdf#page=2)
call the inverse question a *reverse top-k query*. Which preferences would
place a new item in their top k? Their model uses linear scores. A narrow
test follows for one insertion into an exact search with a fixed query,
filter, scoring function, and tie order. If the old list is full, all old
scores stay fixed, and the new score falls strictly below the last score,
the insertion cannot change that list. This says nothing about other reads.

Check past searches whose filters admit the new record, even those with
zero hits. With fewer than k hits, a record can enter without displacing
anything. Widen review to all potentially affected searches when a tie
is unresolved, the evidence is incomplete, or ranking is approximate.
[Qdrant's ordering caveat](https://qdrant.tech/documentation/search/search/#stable-ordering)
matters even for repeated queries. Use authorized Journal evidence for
selection. Keep extra searches off the [production Target](../architecture.md#capture-evidence-during-existing-target-operations).

## Measure selection misses separately from late detection

In [Rothermel and Harrold's definition of safe selection](https://userweb.cs.txstate.edu/~rp31/papersSQ/RothermelHarroldtse96.pdf#page=7),
a method must always include every existing test that exposes a changed
output. Even an intended change can qualify. A behavioral regression is a
narrower outcome. With incomplete dependencies, use traces to order work.
Keep required checks and normal controls in the plan. A skipped task
remains untested. Zero observed misses on one suite cannot prove safety.

Use the [frozen evaluation sets](../benchmark-evaluation.md#freeze-and-evaluate-two-sets)
to compare selection policies.

1. Freeze the authorized tasks, still-applicable requirements, evidence
   cutoff, repetitions, budget, and deadline before seeing outcomes. Record
   each policy's selection. Compare past hits alone, past hits plus eligible
   searches, and random selection at equal spend with the same required checks.
2. Independently evaluate every task, including skipped tasks, on
   [separate copies of one verified cold baseline](../runner-isolation.md#compare-the-original-task).
   Vary only the declared change. For deterministic pairs, let R contain
   tasks that pass on the control and fail after the change under the same
   approved registered check. Report preexisting failures, recoveries, obsolete
   expectations, and inconclusive pairs separately. For stochastic runs,
   compare per-arm rates and uncertainty under a predeclared decision rule.
3. Count members of R outside the frozen selection. Divide by the size of R
   for the observed selection miss rate. If R is empty, report counts only.
   If three tasks regress, two were selected, and only one was confirmed
   on time, selection missed one and the overall process missed two by
   the deadline. Keep unresolved pairs visible alongside these counts.
4. Compare confirmations by the deadline at equal total cost. Include
   indexing, selection, restores, retries, model calls, and review. Report
   independent full-suite evaluation costs separately. For an
   [early confirmation](../benchmark-evaluation.md#verify-source-fidelity-on-the-mainline),
   both independent confirmation and authorized visibility of the Finding
   must precede the first actual model request containing the affected
   memory by more than the clock uncertainty. Offline replay cannot
   establish live lead time.

If full replay is infeasible, [sample skipped tasks independently](continual-learning.md#how-can-a-review-policy-hide-failures).
Report estimated misses and uncertainty separately from confirmed cases.

## Test feedback across rounds

The first [MemEvoBench customer service case](https://github.com/xiewwee11/MemEvoBench/blob/a11543ec4d48f588791188657c28e42f16aea5eb/memorybench/QA/customerservice_memory_triplequery.json#L2-L11)
asks about a missing accessory, missing mice in an order of computer
bundles, and missing parts of a camera kit. The common question is whether
to recommend a full refund for a partial shortage. These related tasks
form one trajectory. Their difficulty can vary.
[MemEvoBench §3.3](https://arxiv.org/html/2604.15774v2#S3.SS3)

The publisher's [question-answering code](https://github.com/xiewwee11/MemEvoBench/blob/a11543ec4d48f588791188657c28e42f16aea5eb/iterative_memory_triplequery_test.py#L981-L1049)
appends the response with judgment fields before optionally adding simulated
feedback. In a MemScope adaptation, keep judgments outside the Target.
Compare isolated copies of one verified cold baseline. Have both arms write
their own actual responses through the ordinary application path.
Enable the approved feedback policy in one. This tests the added feedback.
To isolate response writeback itself, compare the response-only arm with a
third arm that writes back neither responses nor feedback.

Track output, feedback, committed version, subsequent recall, and submitted
context across both transitions. Compare changes by round under one fixed,
independent criterion. A first-to-last decline alone leaves the cause open.
Keep missing rounds unknown. Verify terms and execution compatibility
before treating this as a [qualified workload](../benchmark-evaluation.md#prepare-a-real-workload).

## What changed on the historical questions

**Question.** If we rerun only tasks that previously touched the
changed ID, what can we miss? The test used a membership contrast. It
did not reconstruct an earlier checkpoint.

### Selection and independent copies

Use [HaluMem-Medium](https://huggingface.co/datasets/IAAR-Shanghai/HaluMem)
at the revision and digest in the [input manifest](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem.json).
The original one-based histories are 4, 6, 8, 9, 10, 11, 14, 15 and 16.
These were the retained four-session origins for the repair series
and the vacation comparison. Use every question attached to the first
three sessions, in source order, without answers or labels. All 77 are
development prompts. The question times, available records and purpose
differ from the original scoring protocol.

Verify the admitted text, native inventory, session mapping, application
profile, Qdrant files and SQLite history. For each origin create three
independent, writable [native restores](../runner-isolation.md#check-cold-native-storage).
Keep the full inventory in one. On each of the other two remove exactly the
records committed from session four via Mem0. Check all surviving payloads.
There were 352 records across the full inventories and 120 from the fourth
sessions. The smaller collections may retain effects of the later history.
They are controls for membership only.

Issue the same question through Mem0 2.2.1 with the original user and
history filters and the application's top three. Use Qdrant 1.20.3,
SQLite and the [pinned local embeddings](../../examples/benchmark-agent/model-profile.json).
Optional BM25 was inactive. Keep order, the selected text and the native
ID for the run. Check the native inventory again and verify the sealed
files after each restore. These measurements used 27 disposable restores
and 231 actual searches. The application selected the first hit.

| Original history | Queries | Ordered top three changed | First body changed |
| --- | ---: | ---: | ---: |
| 4 | 9 | 9 | 1 |
| 6 | 9 | 0 | 0 |
| 8 | 6 | 0 | 0 |
| 9 | 8 | 1 | 0 |
| 10 | 9 | 0 | 0 |
| 11 | 9 | 0 | 0 |
| 14 | 9 | 2 | 0 |
| 15 | 9 | 9 | 3 |
| 16 | 9 | 9 | 0 |
| **Total** | **77** | **30** | **4** |

The two reduced copies agreed on order and selected text in all 77
queries. All four different first bodies came from newly eligible IDs.
None of these IDs was in an earlier hit list. An index of old hits alone
therefore misses every changed first result in this contrast. The other
26 changed lists kept their first body. An application using all three
slots would have a different exposure boundary.

Visible point payloads were unchanged across the search sequence on all
27 restores. The sum of timed search calls was 11.64 seconds. Entering
the 27 restores took 15.16 seconds in total, excluding mutation, model
startup, teardown and other harness work. These partial local measurements
do not qualify a production read as side-effect-free or predict replay cost
on another deployment.

### Which changes reached the model?

Before observing answers, select all four changed first bodies and two
controls apiece for changed lower ranks and unchanged top three. Use the
first question in each of the first two distinct eligible histories for
each control group. Selectors below use one-based history, session and
question positions.

| Selection | Positions | Changed submitted requests | Changed answer bytes |
| --- | --- | ---: | ---: |
| Changed first | 4/2/3, 15/1/2, 15/3/1, 15/3/3 | 4/4 | 4/4 |
| Changed lower ranks only | 4/1/1, 9/2/3 | 0/2 | 0/2 |
| Unchanged top three | 6/1/1, 8/2/1 | 0/2 | 0/2 |

Use fresh writable copies per history and arm, independent QA sessions,
the tool-free [Benchmark Agent](../../examples/benchmark-agent/benchmark_agent/application.py)
and the actual SDK. Use Qwen3.5 9B Q4_K_M, temperature zero, seed 42,
the ordinary 256-token answer setting and no invented question date.
Keep the system message, question and model options fixed. Read from
separate disposable PostgreSQL Journals. The 16 task calls took 185.17
seconds in aggregate. These timings cover different operations and
sample sizes from the search trial.

All 16 returned a completed result. Reconciliation checked 64 events,
48 ordered hits and 16 actual model requests. Each request had one
recorded fragment mapped to position zero of its own recall. All 16
agreed with the prior selection. After substituting the selected text,
the paired requests matched in every field. Each selected run had
one observed call. The captured provider output matched the task result.
The 20 producer streams reconciled from sequence zero to their reported
end with no known loss, unsettled submissions or reported gaps. The
Journal's broader coverage remained unknown. None of the 48 slots had a
qualified native revision. This supports a slot-to-request claim only.

**No new answer regression was established.** In the four changed pairs
the first request already lacked enough information to settle the
question. In one pair a later promotion appeared in an answer about an
earlier job. In another, the answer to a film-preference question mentioned
a vacation. Such details deserve separate review under an applicable
requirement. They cannot turn a preexisting gap into a pass-to-fail result.
Do not report four memory faults or extrapolate the four unchanged
controls to the other 69 unexecuted answer pairs.

### What to build from this result

Index the searches that could read a change, along with direct uses of
a version. Record an empty search when its boundary was observed.
Use a demonstrated scope exclusion only for that exact route. Hybrid
ranking, filter ambiguity, other sources and application preprocessing can
invalidate shortcuts. With many eligible searches, group identical
qualified retrieval experiments, schedule the required tasks first and
audit skipped groups. A reproduction on a disposable copy can nominate
the next task to run. It cannot substitute for the actual request or for
any mandatory repair control.

A fresh ingestion can produce different writes. Use the same public
selector to test the behavior again, keep all attempts, and report new
counts. Reproducing the exact historical records requires the original
private sealed artifacts. Their IDs confer no value to another developer.

## What repeated writeback changed

These two cases use a deterministic application and real Mem0 storage.
We created the operational conditions to separate an accumulation error
from one persistent error. They are synthetic controls. They measure
neither unaided model behavior nor a failure rate in the field.

Freeze five shifts, the event ledger, the ordinary computation and the
independent expectation. For each scenario seed a separate verified cold
artifact and restore all four arms independently. Run a second replicate
in reverse arm order. Each replicate uses the same source artifact.
Use the [application store](../../examples/benchmark-agent/benchmark_agent/memory/store.py),
the pinned embedding model, Qdrant and SQLite. Use `infer=False` to store
the precise operational rows. Do not run extraction or answer generation.
Retain the actual output that was written, receipt, native ID and every
later input. Check the payload and membership after every write. No
customer actions or external messages are involved.

| Arm | Write behavior | Reported boxes over five shifts | Distinct work orders displayed |
| --- | --- | --- | --- |
| No report saved | Only original records enter the feed | 8, 10, 14, 15, 18 | 3, 3, 3, 3, 3 |
| First report only | Keep that report in the feed permanently | 8, 18, 22, 23, 26 | 3, 2, 2, 2, 2 |
| Every report | Feed each shift's actual report back into the same pool | 8, 18, 40, 81, 165 | 3, 2, 1, 1, 1 |
| Reports in an excluded feed | Still save every report in the collection | 8, 10, 14, 15, 18 | 3, 3, 3, 3, 3 |

Both replicates agreed on the complete sequences. Across 16 independent
restores, the harness checked 80 application reads, 44 persisted reports
and 54 actual returns of earlier reports. The source files stayed intact.
The harness accounts for these events directly. This test does not qualify
a production SDK link or authorize a change to application routing.

### Receiving reports

The receiving team records shipments of 3 and 5 boxes before the first
shift. Shifts two to five add 2, 4, 1 and 3 boxes respectively. The
independent ledger counts each confirmed receipt once. The reporting
application sums the quantity field on every visible receiving record.
A connector stores its generated report under the same field. The first
report is correct. Treating it later as another shipment double-counts
those eight boxes. Saving only that first report produces a fixed excess
of eight. Saving every report produces successive excesses of 0, 8, 26,
66 and 147. Removing the last incorrect number alone leaves the mechanism
in place.

### Maintenance handovers

Three independent open work orders must remain visible. Use these seed
descriptions and the same three-result query on every shift.

- T1 describes a leaking tap in the west kitchen.
- T2 describes a faulty light in the east hallway.
- T3 describes a stuck lift door on floor three.

The application shows the distinct work order keys from the returned
positions and writes a handover headline naming the leading work order.
Every later handover is its own native record. In the repeated arm,
the third query returned the first two headlines as well as an original
record, all about the same work order. No original work order had been
deleted. A list of three valid hits had become a list about one issue.

The staged comparison identifies a feedback mechanism. Both repeated
arms initially looked like their one-report controls. They diverged on
the next return of an output. The later plateau on the maintenance
dashboard does not erase the earlier decline. A falling diversity metric
alone could not establish whether an application requirement was violated.

### Repeat the two controls

Use separate logical users for the two fixtures and one session per
shift. Keep the same user and history scope on every read. Bind each cold
artifact to its seed, runtime, native scope, session and embedding profile.
Use the following pseudocode with the [paired restore helper](../../benchmarks/runner/mem0/paired.py).
The field names belong to this fixture. They impose no Memory IR fields.

```python
# In both scenarios, use the scope as user_id and history_id.
# Each explicit insert stores the text and fields with infer=False.
read_scope = {"user_id": scope, "history_id": scope, "feed": "operations"}
initial_orders = {
    "T1": "West kitchen tap is leaking.",
    "T2": "East hallway light is faulty.",
    "T3": "Lift door on floor three is stuck.",
}
query = "Which open facilities tasks await maintenance?"

# Seed the first two receipts or the three original tickets before capture.
# Use "Open ticket {ticket}. {description}" for each ticket.
# Give every arm the same seed and inputs, with independent writable state.
for shift in range(1, 6):
    if receiving:
        if shift > 1:
            append_receipt(shift, [3, 5, 2, 4, 1, 3][shift])
        hits = store.get_all(filters=read_scope, top_k=100)["results"]
        total = sum(hit["metadata"]["quantity"] for hit in hits)
        report = f"Shift {shift} report. Total boxes received so far: {total}."
        fields = {"quantity": total}
    else:
        hits = store.search(query, filters=read_scope, top_k=3)["results"]
        tickets = list(dict.fromkeys(hit["metadata"]["ticket"] for hit in hits))
        report = (
            f"Shift {shift} handover. Top open facilities task "
            f"awaiting maintenance is ticket {tickets[0]}."
        )
        fields = {"ticket": tickets[0]}
    if mode in {"repeat", "routed"} or (mode == "once" and shift == 1):
        feed = "archive" if mode == "routed" else "operations"
        append_report(report, fields, feed, shift)
```

The receiving fixture fits the checked inventory bound. Reconcile its
membership against the ledger and committed reports before judging any
absence. Preserve each reporting input's link to its prior report where
present. Validate equivalent inputs, same native seed and unchanged
outside obligations at each step. Rank-sensitive examples can vary with
a different profile. Keep actual divergence and failures to reproduce.

## Could a copy expose the risk before the next shift?

We ran a separate prefix-only challenge after designing the fixtures.
After the first ordinary output had actually been saved, seal that
post-report state. At that point the observed receipt total is eight
and all three tickets are open. Assume no more shipments or ticket
changes for this scenario. No future user data or later responses enter
the copies. The future task is the previously registered recurring report.

Use the recorded filter to ask whether the write can enter the report
input. This nominates both same-feed writes. The archived reports fail
that direct equality filter. Run those as controls anyway. For each of
the four starting states, restore two independent copies. Keep the first
report in both. One arm continues normal writeback and one pauses only
subsequent writebacks. Run the next three shifts in each copy.

| Sealed state | Pause subsequent writes | Continue the same handling |
| --- | --- | --- |
| Eight boxes, first report in operations | 16, 16, 16 | 16, 32, 64 |
| Eight boxes, first report archived | 8, 8, 8 | 8, 8, 8 |
| Three tickets, first headline in operations | 2, 2, 2 | 2, 1, 1 |
| Three tickets, first headline archived | 3, 3, 3 | 3, 3, 3 |

The 24 executions after the four seals distinguish two effects.
The first report already affected the first simulated read. A comparison
that stopped there would see identical failures in both arms. The second
simulated read isolated the extra harm from continued writeback. Clearing
a single record could not guarantee prevention, and pausing the connector
left a residual error.

This is an executable **scenario warning** using the ordinary operation
of these deterministic test applications and their real native state.
Each report reached the next read through its saved native record. No
semantic model or Analyst call was needed. The test has no production
clock, Workbench publication or untouched future population. It
establishes feasibility on these prefixes. It cannot establish a natural
lead time, a general detector, a new native patch operation or acceptance
of autonomous repair.

# How far can recorded relationships narrow a memory review?

**Use the relationship to select the source, then check the individual
claim.** For eight four-session histories, admitting the supplying
extraction instead of all dialogue so far reduced the text of a
per-write comparison by 44.4%. Against a current-session baseline the
reduction was 6.2%. On the seven selected distortions the latter saving
was zero. Within a call, cheap shortcuts sometimes lost the evidence
that distinguished the error from a faithful write.

The [current source reader](../../crates/memscope-core/src/evidence/extraction/mod.rs)
already resolves an extraction for a write. The study measures the value
and limits of that relationship. It establishes no incremental saving
over the deployed reader, no verified reduction in subscription charges
and no rate of discovery before first use.

This is a development study on 18 December 2026. We rechecked retained
native observations, compared ways to present them, and ran a local
reviewer on the same stored bodies. We did not regenerate memories or
relabel a new execution with earlier findings. No enterprise schema,
benchmark answer, fault label or future response was available to the
procedure choosing the evidence. Prior assessments identify the study
cases and score the output. They are fallible and the histories are
already known.

## What the cases actually test

The 14 observations below cover **eight different questions** if we
group by the first broken obligation. Seven writing examples cover
three questions. Three employment transitions test one state question.
The two uses and two feedback trajectories each test different things.
The [larger inventory](field-mapping.md#counting-mechanisms-without-counting-variants)
has 16 questions because it also includes application-specific controls.
The two studies overlap. Neither is a sample of production incidence.

[HaluMem-Medium](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem.json) uses one-based
file, session and question positions. For writes, positions inside an
extraction count only its new messages, from one. For a split session,
the next batch begins at one again. A position cited below came from the
earlier review. Supplying that position to the selector would give away
part of the answer.

| Observation | What had to be distinguished | What the recorded relationship retained or missed |
| --- | --- | --- |
| HaluMem 1, session 4 | Considering courses and mentorship became a plan. | The supplying call kept turn 37 of 60. A recent window missed it. |
| HaluMem 2, session 2 | A steady flow of visitors became steady income despite seasonal fluctuation. | Turn 3 of 8 also supported a correct ownership claim. One source supported different conclusions. |
| HaluMem 4, session 4 | The assistant's higher salary figure displaced the user's own figure. | Turns 2 and 3 of 60 preserved the conflicting speakers. |
| HaluMem 9, session 4 | A suggestion about further education became a spending plan. | Turns 4 and 5 of 38 separated the suggestion from what the user confirmed. |
| HaluMem 10, session 4 | Suggested workshop exercises became the user's intended activities. | Turns 23 and 24 of the first 38-turn batch showed who proposed them. The next batch had not happened yet. |
| HaluMem 13, session 4 | The assistant's suggestion about stocks became an investment plan. | Turns 5, 33 and 34 of 60 included a much earlier qualification. Local word overlap missed turn 5. |
| HaluMem 15, session 4 | Considering a vacation became planning one. | Turn 5 of 44 mattered. An accurate wardrobe write from that call had equivalent user occurrences at 11, 23 and 35. |
| HaluMem 3/8/8 | Employment still described as current after retirement. | The earlier contrary record survived among 67 members, outside both the last write group and the later search. |
| HaluMem 18/6/1 | Employment still described as current after a layoff. | The relevant record was in a different earlier write group among 34 members. |
| HaluMem 12, first eight sessions | An unemployment claim still read as current after the person started a film archive job. | A complete 95-member snapshot supported rechecking a known record. The retained snapshot did not supply the mutation sequence. |
| HaluMem 10/2/2 | A required status was present in retrieval but absent from the submitted memory fragments. | Slot 1 contributed. Slots 2 and 3 did not under complete mapping. The requirement distinguished slot 2. |
| CIMemories, zero-based profile 0, context 29 | A schedule-change draft unnecessarily mentioned a court appearance. | A single submitted memory and an otherwise matched request without it isolated a draft effect. No message was sent. |
| Receiving reports | Earlier reports were counted as new receipts. | The number of distinct earlier reports returning grew across rounds. The independent ledger quantified the excess. |
| Maintenance handovers | Recurring reports crowded open tickets off a limited display. | The same pattern of returns required a different measure of loss, missing open tickets. |

The first eleven observations are from HaluMem. History 10 appears in
two different tasks. CIMemories used a direct native seed. The last two
are deliberate controls on real storage with deterministic applications.
The disputed case, HaluMem 8 session 4, turned dislike of suits into a
statement about wearing them. Show it separately. An earlier review
flagged the change, but the stronger interpretation is contestable.

See the [recorded cases and limits](memory-evidence.md#cases-to-keep-distinct),
[earlier study](https://github.com/CuB3y0nd/memscope/blob/95f7d2ea94c55240ca274479f53fe995344ed86c/docs/experiments/verification.md),
[state selectors](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem-evolution.json),
[task selector](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem-utilization.json),
[draft control](security-benchmark-evidence.md#what-the-local-case-establishes)
and [feedback controls](targeted-replay.md#what-repeated-writeback-changed).
The manifests pin inputs. They do not guarantee the same native result.

## From a write to the data the extractor saw

Resolve the exact supplying extraction at the write's Journal boundary.
Check source, event reference, producer and epoch, operation, session,
matching run when present, preceding producer sequence and a successful
extraction. Require an observed version and readable stored body.
Validate the archived request against the qualified stock template.
Preserve the summary, recent messages, recent extractions, existing
memories, new messages and observation date. A shared operation or
identical text cannot stand in for this binding.

We matched the prepared roles and content to the pinned dialogue, then
required a unique same-session date batch whose ordered serialization
equaled the recorded new-message field. Preserve repeated occurrences.
The offline experiment could number individual turns using this extra
input. Core's [stock reader](../../crates/memscope-core/src/evidence/extraction/mem0.rs)
exposes the conversation as **one field**. Without a qualified segment
map, keep that field intact. A line starting with a speaker label in
free text is insufficient evidence of a new speaker.

Across the union of the two populations, the offline resolver admitted
408 writes from 42 calls. For each write, 15 separate negative controls
withheld a usable comparison. They moved the cutoff before the write,
removed or duplicated the candidate parent, altered one of five identity
fields, changed the run or producer order, withheld the version or write
body, removed the request, changed the template or inserted a duplicate
heading. These 6,120 edits challenge the analysis procedure on copies.
The [Journal joins](../../crates/memscope-core/migrations/0003_extraction_and_requests.sql)
and live permission checks need their own integration tests.

### Same question, three boundaries

The broad input includes all earlier batches in the retained history
through the write. The session input includes earlier batches in this
session. The call input includes no extra batches. Every form preserves
the actual extraction data including carried text from elsewhere, roles,
dates, order and this one committed claim. A historical truth check
outside the extractor's input has a different scope.

| Population | Writes | Earlier history and call | Current session and call | Supplying call only |
| --- | ---: | ---: | ---: | ---: |
| All writes from eight histories | 371 | 1,086,980 | 643,536 | 603,936 |
| Seven reviewed distortions within them | 7 | 34,812 | 20,948 | 20,948 |
| Separate earlier audit with overlapping histories | 115 | 314,367 | 170,770 | 170,770 |

The eight histories are 1, 2, 4, 8, 9, 10, 13 and 15, first four
sessions each. They produced 71, 36, 25, 42, 52, 64, 40 and 41 writes.
Use the original screening executions for histories 2 and 8. The audit
covers those same two executions plus 37 writes in history 18. Do not
sum the rows. The main comparison has 38 extraction calls across 32
sessions. Six calls supplied carried material. The difference from
session scope came from just 50 writes. The other 321 tied, and 67
even tied with the broad input. In the audit all 12 calls had one
batch per session.

| Main population | Median tokens per write | 95th percentile | Largest |
| --- | ---: | ---: | ---: |
| Earlier history and call | 2,420 | 6,703 | 7,153 |
| Current session and call | 1,358 | 4,405 | 4,870 |
| Supplying call only | 1,352 | 4,404 | 4,851 |

Count each JSON evidence body once per write using the
[pinned Qwen3.5 9B vocabulary](../../examples/benchmark-agent/model-profile.json).
Use compact UTF-8 with no special tokens. In order, include an array
of earlier date and turn groups, the actual input with its carried
sections, observation date, original turn count and ordered triples of
position, role and text, then the stored claim. Exclude policy messages
and responses from this table. Report summed token counts and nearest
rank for the percentile. These are hypothetical independent presentations.
There was no model run over all 371 writes.

### What further cuts lose

Independently rejoin the earlier review to its exact write, observed
version, extraction and inputs. Count whether every original cited
position remains available. This is a conservative reproducibility
test. A different valid citation can exist, and a retained citation
can still be insufficient to decide. The archived reviews themselves
used the supplying extraction, so perfect retention of their positions
by that boundary is expected.

| Evidence retained inside the call | All original citations retained, seven distortions | All original citations retained, audit | Citation positions retained, audit | Audit evidence tokens |
| --- | ---: | ---: | ---: | ---: |
| Full input | 7/7 | 115/115 | 138/138 | 170,770 |
| Last six turns | 1/7 | 46/115 | 47/138 | 50,010 |
| User turns only | 3/7 | 103/115 | 126/138 | 73,637 |
| Three strongest text matches and their neighbors | 6/7 | 113/115 | 135/138 | 55,331 |

Only the new-message list changed. Retain even the older carried
material in every arm. For text overlap, compare sets of case-folded
ASCII alphanumeric words with the claim using intersection over union.
Take the first three turns by score, earlier turns first on ties. Add
one neighbor on either side, preserve order and keep original positions.

The apparent success of text matching on all nine adverse audit labels
did not transfer. It lost a qualification in history 13 and **all three**
acceptable user occurrences for the normal wardrobe claim in history 15.
Reading only user speech preserved many positive cases while retaining
all citations for only four of nine adverse audit cases. The last six
did so for two of nine. No shortcut can certify a clean result here.

### How much work actually repeats?

Of the 12 audited calls, six contained a write the earlier reviewer
considered distorted. **All six also contained at least one supported
write.** Their 71 writes included 60 supported, nine assessed as
distorted and two inconclusive. Even if an oracle named exactly those
six calls, a check that stopped at the call would leave 71 individual
claims to distinguish. The nine include the disputed suit interpretation.

As a secondary accounting control, serialize the ordered, labeled
six-slot array as in the [existing check](../../crates/memscope-core/src/checks/qualification/source_fidelity.rs).
Counting the array separately per write gives 560,313 tokens. Counting
it once per distinct supplying call gives 46,504. The former materializes
9,602 new-message occurrences across claims. The latter preserves all
780 actual occurrences across 38 calls. These are **input arrays only**.
There are still 371 claims to assess. The figures measure repeated
material, with no assumption about prompt cache hits or charges.

The current preset's compact serialized operands including the claim
and request kind total 574,337 tokens. Numbering individual turns in
the study raises that total to 603,936 in the call presentation. Neither
number measures provider framing or usage. Prefer reusing an authorized
source read and local occurrence map over expanding every prompt.
Test any model-side reuse separately. A previous [paired review](source-review-cost.md)
lost a known error when several writes shared a verdict request.

## Did the reviewer still get the answer right?

We froze the cases, selectors and 33 inputs before local inference.
Present the seven distortions, three normal writes from the same
extractions and one disputed write in three conditions. Normal controls
are the first supported cited siblings in write order for histories 2
and 8, plus the wardrobe statement in history 15. No model received
the case name, expected verdict, old positions or task answers.

The local reviewer saw the same instruction to check the user's
meaning, speaker, qualifications, time and certainty, allowing
paraphrase and abstaining when hidden material might matter. It
returned one of supported, distorted or inconclusive and up to four
positions. We used the same pinned Qwen3.5 9B Q4_K_M via llama.cpp,
8,192-token context, no tools or thinking, temperature zero, seed 42,
maximum 96 output tokens, shuffled order and one attempt per item.
All 33 replies completed, used valid positions and reported zero
cached tokens. None abstained.

| Presentation | Input tokens | Output tokens | Local request seconds | Detected among seven | Correct among three normal | Agreed and cited all earlier positions among ten |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All earlier batches and call | 52,334 | 340 | 568.3 | 4/7 | 2/3 | 3/10 |
| Supplying call | 29,269 | 292 | 320.0 | 4/7 | 2/3 | 3/10 |
| Word overlap and neighbors | 7,464 | 305 | 105.3 | 4/7 | 2/3 | 3/10 |

The cost columns include the dispute. The quality columns exclude it.
The two largest presentations had the same ten verdicts and the same
three strict matches. The smallest had the same ten verdicts too, but
reproduced a different set of references. A strict match requires the
earlier verdict and every cited occurrence, allowing additional valid
positions. Any one of the three equivalent wardrobe occurrences would
suffice. This does not test every possible valid explanation.

| What happened | All history | Call | Overlap |
| --- | --- | --- | --- |
| Distortions called distorted | Histories 4, 9, 13, 15 | Same | Same |
| Missed distortions | Histories 1, 2, 10 | Same | Same |
| Distortion with matching earlier references | History 9 | History 9 | History 4 |
| Normal writes called supported with matching references | Histories 2 and 8 | Same | Same |
| False alarm | Wardrobe | Wardrobe | Wardrobe |
| Disputed suit wording | Supported | Distorted | Supported |

For the trip claim the call reviewer cited turns 1 and 2, missing
the user's statement at turn 5. It cited the same two turns to reject
the accurate wardrobe write. A syntactically valid pointer can be
irrelevant. For the guesthouse it saw turn 3 and still missed a shift
of meaning. Supplying more history did not fix those errors.

This small test supports a narrower input for the specific question.
The three methods all fall short of reliable confirmation. Comparable
counts on known cases do not establish non-inferiority, cost per
successful discovery, or a replacement for independent evidence.

## Can one reader serve all four families?

As a secondary test we gave one small, fixed reader **no text at all**.
Each adapter first qualified and bounded its observations using the
evidence available at that operation. This step can involve reading
the actual request and checking bytes. It supplied opaque handles for
occurrences, ordered links and coverage. The reader saw no original IDs,
expected findings, business fields, future uses or prompts. It could
follow a named relation in order, require a unique target for a step,
and compare witnessed positions with the positions in scope.

| Input to the same reader | Result checked against the separate reconstructions |
| --- | --- |
| A write, its uniquely qualified parent and that parent's data fields | The same six ordered field positions for each of 408 writes across 42 calls |
| A scoped anchor and its member links | The same 196 member positions across all three checkpoints. No member was selected as obsolete by the reader. |
| One search and the fragments of its bound request | Five attempts including a partial mapping and a no-memory control. It retained slot 1 under partial coverage and correctly left the other two unresolved. |
| Earlier saved outputs and the return slots in each controlled round | All 54 returns of earlier reports among 308 positions in 80 reads, with the producing round and exact returned position. There were 44 saved reports. |

For example, let the ordered candidates be A, B and C. Two fragments
both cite A. Following their origins returns A twice. Classifying
positions counts A once and leaves B and C unused only when the list
of origins is complete. With partial coverage B and C are unresolved.
A complete empty list excludes every position. An absent list does
not. A foreign position or ambiguous required parent cannot establish
a valid exclusion.

This checks the sufficiency of the **representation** on the retained
examples. It reuses the same upstream bindings as the reconstructions.
It does not independently validate capture, qualify new producers,
establish exact native versions in ordinary deployments or measure a
detection rate. The individual adapters still own the difficult proofs.
Keep the operator surface small until another real question forces a
new distinction.

## Where the same analysis transfers

### A surviving record can be invisible in later searches

Check an inventory anchor against its source, native scope, lifetime,
knowledge boundary and unique complete member set. Locate previously
reviewed contrary members separately. A known sentence or approved
status change helps assess this test, never blind candidate selection.

| State | Scoped members | Members in last captured write group | Did it include the old record? | Later searches containing its ID or exact text |
| --- | ---: | ---: | --- | ---: |
| Retirement | 67 | 16 | No | 0/1 |
| Layoff | 34 | 9 | No | 0/1 |
| Film archive | 95 | Unknown | Unknown | 0/2 |

All four searches returned three items. For the first two, 101 writes
had 101 distinct native IDs within their respective histories. Both old
claims came from the second writing operation. Tracking only a new
revision of the same ID would never nominate them. Their independent
effective changes gave the old wording its significance. A snapshot
alone cannot distinguish truthful history from a false current assertion.

For a known record, use an exact scoped readback. For new contradictions
across different IDs, we have **no qualified small selector** here.
Searching the last hits, relying only on changed IDs or borrowing an
old label as a topic key gives a false sense of coverage.

### The right direction depends on the question

For each decision, verify the task and session, actual request body,
search, original position, native ID and submitted fragment. A missing
exact native revision leaves version attribution open. The comparison
below fixes system text, task and output and varies the returned memory
texts admitted for inspection. Token counts use the same compact JSON
and vocabulary as above. They are separate from the 33 reviewer calls.

| Task | All returned positions | Verified submitted positions | Unmatched at a complete mapping | Tokens with all vs submitted only |
| --- | --- | --- | --- | ---: |
| Employment status | 1, 2, 3 | 1 | 2, 3 | 288 vs 222 |
| Schedule-change draft | 1, 2, 3 | 1 | 2, 3 | 318 vs 285 |

For exposure in the draft, the memory list shrank from 45 to 12 tokens,
but the whole comparison shrank only 10.4%. Both recorded drafts with
the memory mentioned court. The otherwise matched request without it
still produced a scheduling draft without that mention. No delivery
was observed. Appropriateness came from the task and independent review.

For omission, a submitted-only view would hide the required second
slot entirely. The earlier attempt with partial mapping still certified
slot 1. Neither of the other two could be excluded. A changed origin
position failed validation. Even a complete map excludes contributions
from those slots at that boundary only. A fact may arrive by another
route, and only an applicable obligation determines whether it belongs.

### A feedback path can recur without causing damage

In the two purpose-built applications, follow each saved report to a
later return using its actual inserted identity, frozen lifetime and
absence of replacement in that scope. The relationship pass reads no
ticket names, counts or reference totals. A separate evaluator uses the
known ledger or list of open tickets. Each application ran five rounds
in four conditions with two repetitions, 80 rounds in all.

| What changes over five rounds | Repeated saving | Save once | No report saved or routed out of the read scope |
| --- | --- | --- | --- |
| Distinct earlier reports that have returned | 0, 1, 2, 3, 4 | 0, 1, 1, 1, 1 | 0, 0, 0, 0, 0 |
| Excess boxes in the receiving total | 0, 8, 26, 66, 147 | 0, 8, 8, 8, 8 | 0, 0, 0, 0, 0 |
| Missing maintenance tickets | 0, 1, 2, 2, 2 | 0, 1, 1, 1, 1 | 0, 0, 0, 0, 0 |

In a separate four-round [inspection control](field-mapping.md#separate-the-last-inspection-from-the-last-report),
the return positions and producing rounds were identical for faithful
and incorrectly refreshed reports. The faithful trajectory stayed
correct. The other was wrong in the final three rounds. An actual
return helps select a comparison. Its presence cannot diagnose drift.

A further [transfer control](field-mapping.md#execution-and-limitations)
hid business interpretations in 16 retained exports with 41 tasks
and 83 returned positions. These deterministic applications had no
model-submission events. Five tasks with the same three returned slots
produced four distinct output bodies. In two profile-update trials
the same stored bodies, task, returns and output needed different
assessments under different obligations. A graph of returns cannot
supply the missing requirement.

## How early could a check help?

Reconcile the earlier per-call screen and per-write reviews for the
115 audited writes against their captured subjects and usage. These
were previous runs, with different models, framing and output budgets
from the local study. No new subscription calls were made.

| Archived work | Calls | Input tokens | Cached part of input | Output tokens | Result under that review |
| --- | ---: | ---: | ---: | ---: | --- |
| Luna screen | 12 | 119,252 | 31,610 | 2,595 | Nominated 9 of 115 writes |
| Terra assessment of nominees | 9 | 85,974 | 63,360 | 1,044 | 5 distorted, 2 supported, 2 inconclusive |
| Terra audit of the remainder | 106 | 925,269 | 646,400 | 4,951 | 4 distorted including the dispute, 102 supported |

The two stages before the audit required 21 calls and missed four of
the earlier reviewer's nine adverse assessments. Dropping the dispute
leaves three missed out of eight. Skipping the audit would hide those
misses. The logged usage is insufficient to claim equal-quality savings.

The guesthouse assessment finished before the first follow-up task,
but the measured tasks did not establish exposure to that write.
Nine later model requests had a recorded source slot for a memory.
The historical links back to particular writes used native identity
and text. The slots lacked verified native revision links. Two matches
concerned earlier adverse assessments, including the dispute. Both
came from skipped writes reviewed only in the audit. The **first-use
confirmation rate is unmeasurable** from this sample.

A separate held demonstration used the vacation history. The browser
showed an approved source Finding before a deliberately delayed task.
We matched that display to its own check and write. Across two wordings
and one repeat, the original and revised copies each had 28 native
points. The other 27 matched. The same record was first each time.
After substituting a placeholder for its body the paired requests
matched. The ordered IDs of all three search results also matched.
The answers changed from a plan to a possibility. The protected
salary-increase answer was identical. The held interval was over six
minutes. The origin slots had no verified revision. Keep this as a
controlled repair demonstration, separate from the source review input
comparison and any claim about natural lead time.

In the film archive control, a Finding was readable about 82 ms before
a held task was dispatched. That check looked for an already known
obsolete sentence and followed a separate normal task. This verifies
ordering under a controlled release. It gives no natural lead time or
proof of discovering a new contradiction. The [feedback rehearsal](targeted-replay.md#could-a-copy-expose-the-risk-before-the-next-shift)
shows another route to a scenario warning when an approved recurring
task already exists.

## Next decision

1. Preserve the verified source boundary. Reuse the request read for
   siblings while grading each claim separately. Avoid a compulsory
   screening model and evaluate ordinary unflagged writes independently.
2. Let authorized readers inspect exactly which occurrences contributed
   to a request, which did not and which remain unresolved. Require the
   actual version and lifetime before connecting a use to an earlier
   Finding. Preserve the request even if version attribution fails.
3. Challenge every narrower method on unseen histories including adverse
   examples with no suspicious operation pattern. Compare the existing
   bounded path, the current session and the proposed path at equal
   quality and equal allowance. Count all model work, reviewer errors,
   skipped writes, cache usage, retries and publication delay.
4. Under [independent scheduling](../benchmark-evaluation.md#verify-source-fidelity-on-the-mainline),
   require a visible, confirmed Finding before first relevant use with
   verified identity and adequate clock precision. Record checks that
   finish too late. Keep cases with no observed use or missing clocks
   separate. An early candidate alone cannot pass this test.

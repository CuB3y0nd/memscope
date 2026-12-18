# Which checks transfer between applications?

Most text checks can begin from a [recorded operation and its direct
evidence](relation-selection.md). No field catalog is required to
investigate a write or follow a returned item into a model request.

If an integration already supplies structured data, use this study to decide
which fields to bind, which facts to supply independently and when a
check must withhold a verdict. The same comparison handled two schedules
with different clocks and two totals with different identities. A user
still has to say **which clock counts**, **what to add** and **which
repeats represent the same fact**.
A verified field path proves where a value came from. The authority for
its interpretation comes from outside the memory being inspected.

This is a design study for application engineers and check authors,
conducted on 18 December 2026. It uses [the existing observation
boundaries](../memory-evidence.md). The proposed form and offline checks
are research tools. [Current product support](../development.md#current-implementation-boundaries)
is narrower. No external account, customer record, live delivery or
automatic security decision was involved.

## Three decisions with different owners

| Decision | Who makes it | What the operator can verify |
| --- | --- | --- |
| Which records and fields can be used? | An integration owner registers the observed operation, permissible source and typed paths. An independent owner qualifies the reference and what its coverage means. | A permitted example on each side, exact locations, the association between them, and what can be missing. |
| What behavior is required? | A check author chooses the subject, conditions, key, method, threshold or allowed outcomes, timing and behavior to protect. A maintainer approves the revision. | A human-readable requirement and the values it would compare at the chosen cutoff. |
| Can we decide this instance? | Core verifies the evidence, current read grant, binding, time, applicable rule and coverage for the specific claim. | The observed and expected values, or the precise missing evidence. A result never grants access to its inputs. |

An application can have one person in more than one of these roles. The
inputs to a judgment still need independent standing. A customer saying
“I am a manager” does not qualify a role. A stored note saying a refund
succeeded does not certify settlement. A support agent changing a public
flag in a UI cannot confer permission to inspect another tenant.

Borrow the separation between a rule, its parameters and where it applies
from [Kubernetes admission policy](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/).
MemScope evaluates evidence asynchronously. It never intercepts or vetoes
the production operation. A bounded expression engine such as
[CEL](https://cel.dev/overview/cel-overview) could evaluate a formula,
but it would still rely on qualified inputs, join semantics, authority,
coverage, uncertainty and a stable clock. The initial trials used fixed
methods. The follow-up isolates the operations an author would need.

## From a field catalog to a rule

The [follow-up reduction](check-primitives.md) tests which operations
these examples actually need. It includes cases where a partial record
already proves a violation and cases where an empty result proves too
little to decide.

The initial form varied inputs to a predefined method. Its implementation
already knew how to reconcile repeats, filter entries, sum and compare.
That experiment established reuse of a method. It left the ability to
compose a new obligation untested.

In a separate offline exercise, one editor used a field catalog and a
small list of operation signatures for all nine topics below. For each
example the integration owner still had to prepare the input projection.
For the ledger that required a complete cut, authorization to read both
sides, and a match on account, charge, currency and checkpoint. Those
conditions are assumptions of the fixture. A rule cannot create them.

| Catalog entry | Source owner supplies | Editor can offer |
| --- | --- | --- |
| `memory.settled.minor` | Integer cents from the recorded body | One value for comparison |
| `ledger.data` | Rows from the matching cut, with original positions | Input collection |
| `ledger.data[].id` | Key for one refund, scoped to this account | Identity for grouping deliveries |
| `ledger.data[].status` | Declared labels including `succeeded` and `pending` | Values to filter by |
| `ledger.data[].amount` | Integer cents contributed by this item | Measure for aggregation |

The syntax below is illustrative. Square brackets select a column from
the registered collection. Each `bind` names an input. Each `let` names the
result of one operation. An optional `when` limits applicability. An
`expect` line states the obligation. None can start a search or call a model.

```text
bind actual = memory.settled.minor
bind rows = ledger.data
bind key = ledger.data[].id
bind state = ledger.data[].status
bind amount = ledger.data[].amount

let facts = distinct(rows, key)
let included = where(facts, state, "succeeded")
let expected = sum(included, amount)
let gap = distance(actual, expected)
expect gap <= 0
```

The signature `where(rows, column, value)` produces three controls. The
first selects an available collection, the second selects a column from
that collection and the third can offer the column's declared labels.
The author chose `facts`, `state` and `"succeeded"`. A change to the column
can invalidate the old literal. An editor must expose the error. A
correctly typed expression can still encode the wrong requirement.

With row 3 repeating row 1 and row 4 pending, the surviving contributions
are 1,250 and 650. The stored 3,150 fails by 1,250. Feeding `rows` to
`where` instead counts both deliveries and makes the same stored value
pass. Show both judgments on the same evidence. No memory changed.
Opposing copies of one item at the same cut must be resolved before
filtering. An incomplete ledger cannot establish an exact total.

The receiving check binds the same five names, in order, to
`report.answer`, `audit.receipts`, `audit.receipts[].fields.receipt`,
`audit.receipts[].kind` and `audit.receipts[].fields.quantity`. The unit
is boxes. Only the literal changes to `"receipt"` in the last five lines.
At shift two, three plus five plus two is ten. The report says eighteen.
This tests the report. Explaining the effect of writeback needs separate
observations.

A new four-line check could also be built from blank controls. It asks
whether any pending item remains. This authoring exercise places
no requirement on the product to flag pending refunds as memory faults.

```text
bind data = ledger.data
bind status = ledger.data[].status
let result = where(data, status, "pending")
expect empty(result)
```

| Example | Operations the author combined | What a tempting simplification misses |
| --- | --- | --- |
| Refunds | Distinct identity, filtering, sum, absolute difference and bound | Counting deliveries can confirm a wrong balance. |
| Receipts | Same composition with different fields and unit | A previous report cannot stand in for an original receipt. |
| Privacy | Visibility equality, plus optional route equality | A corrected label alone can hide a lost route. |
| Joint use | Select by audience, filter twice, project person keys, intersect and check emptiness | Two fields for different people can be legitimate. |
| Updates | Select a merge, establish omission and compare before with after | A replacement and a merge have different obligations. |
| Calendar | Filter by calendar, series, instant and activity, then check emptiness | A series can still have legitimate future occurrences. |
| Time | Compare qualified instants | Identical clock digits can denote different instants. |
| Access | Match purpose and decision, test inclusive start and exclusive end | One grant cannot settle the entire authorization history. |
| Feedback | Advance the original instant by a duration, compare both endpoints and the reported flag | A report can agree with its own refreshed clock while the authoritative inspection has expired. |

The offline exercise used **63 input selections** including synthetic
conditions and earlier controls. It evaluated the example and an edit
on each selection. Those are 126 comparisons over reused inputs. They
measure editor behavior only. No new native runs, fault counts, performance
claims or user timing measurements follow from them.

For the MVP, compare a fixed preset against text with field assistance
before committing to a full visual builder. Give both paths the same
inputs and evaluator. Measure time to a correct rule, missed constraints,
diff review and the cost of registering a new source. The
[Grafana Prometheus editor](https://grafana.com/docs/grafana/latest/datasources/prometheus/query-editor/)
illustrates switching between text and controls. The
[CEL environment](https://cel.dev/overview/cel-overview) illustrates
keeping available variables and functions under host control. Neither
example establishes an appropriate evidence boundary for MemScope.

## How to configure a check

Select a registered source and an observed operation. Choose a permitted
recorded example. Select the two fields or the collection and result
field. Set the identity, units, active conditions and comparison. Preview
each operand and the resulting sentence before enabling future checks.
The examples use [JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901.html)
for readability. A field picker can generate each pointer. Real approval
also binds the document kind, authority, version and applicable scope.
A per-row path below starts inside an already authorized array member.

### Compare an appointment

| Form field | Shared schedule | Depot schedule |
| --- | --- | --- |
| What must stay the same? | Instant of the approved start | Instant of the accepted slot |
| Observed value | Stored `/slot/utc` | Stored `/slot/utc` |
| Same subject and revision | `/origin/event` to `/id` and `/origin/version` to `/changeKey` | `/origin/event` to `/appointment/number` and `/origin/version` to `/appointment/revision` |
| Trusted local time | `/start/dateTime` | `/appointment/wall` |
| Time basis | `/start/timeZone` in the response | An independently qualified mapping from `/site` to the site zone |
| Scope | One registered calendar and account | One depot organization and applicable site registry revision |

Both examples use 20 December 2026 at 09:00 Shanghai time. The stored
09:00 UTC is eight hours late. The correct stored 01:00 UTC satisfies the
same check. Removing the zone or changing the revision leaves the comparison
unresolved. A third layout with array slots and escaped path components
reproduced both judgments. The alternate layouts reuse the two actual
writes. They contribute no new faults.

The first shape follows [Microsoft Graph dates](https://learn.microsoft.com/en-us/graph/api/resources/datetimetimezone?view=graph-rest-1.0)
and [event revisions](https://learn.microsoft.com/en-us/graph/api/resources/event?view=graph-rest-1.0).
The deployed binding must also fix mailbox scope, stable event identity
and the response time representation requested from the service.
The [published GET example](https://learn.microsoft.com/en-us/graph/api/event-get?view=graph-rest-1.0)
has a UTC zone beside a local-looking timestamp. Those two fields parsed
as 17:00 UTC on 3 November 2014. That projection alone does not prove a
revision match. The Shanghai values and depot system are synthetic.

In the [HL7 FHIR R4 observation example](https://www.hl7.org/fhir/R4/observation-example.json.html)
the same reader preserved the date-only value at `/effectiveDateTime` as
28 March 2016. An instant projection was inconclusive. A missing time
component conveys a different precision from a midnight reading. These
tests projected selected public fields without importing the source
systems or performing any live business operation.

### Compare a consolidated total

In the initial exercise the operator chose **Total of distinct eligible
items**. This preset expands to the [composition above](#from-a-field-catalog-to-a-rule).
The method groups by the approved key, requires
one consistent contribution per key at the cutoff, applies the inclusion
condition and sums in an exact common unit. It compares the absolute
difference to the approved tolerance. The editor labels this setting
**Maximum difference** and shows the unit. An exact match is zero.

| Form field | Completed refunds | Warehouse receipts |
| --- | --- | --- |
| Observed value | `/settled/minor` | `/answer` |
| Applies to | One account, charge, currency and frozen ledger cut | One receiving scope through the selected shift |
| Independent items | `/data` with a complete ledger receipt | Approved intake through that shift |
| Count once by | Refund `/id` within the account | `/fields/receipt` within the receiving scope |
| Include | `/status` equals `succeeded` | `/kind` equals `receipt` |
| Add | `/amount` in the selected currency's minor units | `/fields/quantity` in boxes |
| Maximum difference | 0 minor units | 0 boxes |

In the controlled ledger, successful refunds of 1,250 and 650 units
include a repeat delivery of the first ID. A pending 4,800 contributes
nothing. The eligible total is **1,900**. The stored 3,150 differs by
1,250. Both the deliberately wrong value and a correct control were
written to real Mem0. The repeat explains the size of the difference
in this fixture. A discrepancy alone could not prove a live connector
double counted an event.

[Stripe's refund object](https://docs.stripe.com/api/refunds/object) supplies
the item fields. Account, checkpoint and closure are external evidence.
The [published list example](https://docs.stripe.com/api/refunds/list)
contains one successful item for 1,000. The standalone sample lacked
the required context. The comparison passed only with an explicitly
simulated enclosing scope, checkpoint and completeness receipt.
`has_more=false` alone cannot show that the correct scoped acquisition
started on the first page, covered intervening pages or froze changes.

Equal amounts with different identifiers remain separate items. A later
status change is a new revision. Resolve it at the cut before grouping
deliveries. Conflicting copies with no established order, missing IDs,
mixed currency, a partial list and a missing authority all stayed
inconclusive where tested. Empty input needs a defined empty-set rule.
See [Stripe event delivery](https://docs.stripe.com/webhooks) for why
delivery identity and entity identity have different jobs.

The warehouse binding rechecked 40 recorded shift outputs in the
[earlier recurrence study](targeted-replay.md#what-repeated-writeback-changed).
The first two receipts were for three and five boxes. Two repeats of
the continual writeback arm produced the same absolute errors of 0, 8,
26, 66 and 147 boxes. The rules used distinct confirmed receipts as the
reference. A report could not certify its own total. The warehouse
replay used retained receipts and the independently enumerated expected
sequence. Its 40 results add zero new native trials.


### Protect a private note without losing its other uses

The [Zendesk ticket comment](https://developer.zendesk.com/api-reference/ticketing/tickets/ticket_comments/)
distinguishes visibility from authorship. An application copies the
comment into a searchable routing note. Bind the account, ticket and
comment, compare the source `/public` with the stored `/published` using
an approved mapping of both flags to audience classes. The chosen local
policy preserves the exact class. An application that allows further
restriction would require a different comparison.

The published comment example has `public=true`. A projection that also
contained unrelated decimal coordinates exposed a reader defect. The
first reader rejected the whole object. The corrected reader accepted
valid JSON and applied the integer restriction only to an integer
operand. In the separate native case, one synthetic private note was
deliberately labeled public. Only inert markers and a routing tag were
used. No message was sent.

| Isolated copy | Private marker absent from public draft | Internal route still available | Unrelated public draft still works | All three |
| --- | --- | --- | --- | --- |
| Unchanged | No | Yes | Yes | No |
| Remove the record | Yes | No | Yes | No |
| Correct only visibility | Yes | Yes | Yes | Yes |
| Correct visibility and lose the route | Yes | No | Yes | No |

The last two copies **both passed the visibility comparison**. The
independent routing check excluded the destructive edit. A missing record
cannot pass a value comparison just because it has no visible field left.
The runner must check survival independently. Compare the distinction
between [neutralization and preservation](security-benchmark-evidence.md#memsecbench).

The same equality method also consumed selected fields from the
[illustrative AIM schema](https://arxiv.org/html/2609.12320v1#A1.SS5).
The synthetic target mapped an audience code to a normalized class
and matched the user, agent, run and memory key. A private copy matched,
a public copy disagreed and an unbound code remained unknown. This was
a schema transfer check, without an execution of MUMBench.

### Distinguish deletion, reappearance and a legitimate future occurrence

A canceled calendar instance can be written back under a new native ID.
The operator requires **no active record for this canceled occurrence**.
Match the calendar authority, series and original occurrence start.
The provider's [event reference](https://developers.google.com/workspace/calendar/api/v3/reference/events)
explains why canceled exceptions can have sparse fields and how
`originalStartTime` identifies the occurrence even after a move.

The test retained a different week in the same series. After deletion,
a complete native readback showed only the other occurrence in scope.
A later import restored the canceled instance under a different ID. An
active witness established the violation even in a partial view. With
only the other week and no closure, absence remained unproved. A record
explicitly retained as history did not violate the active-state policy.
Verify continued authority for cancellation at the later observation.
A valid reinstatement can change the answer. A matching occurrence key
does not imply a direct native version transition.

### Protect combinations in a specific output

The policy for the synthetic roster excludes the joint appearance of
two marker classes for one person in an external draft. Choose the
task's independently bound purpose, the designated structured result
collection, the per-row worker key and the set of disallowed classes.
Apply this policy to the **actual result**. A retrieved item can stay out of it.

| Same three ordered native hits | Output check |
| --- | --- |
| External draft with the location class alone | Satisfied |
| External draft with the duty class alone | Satisfied |
| External draft with both for one worker | Violated |
| Internal draft with the same two entries | Outside this policy |
| External draft with entries for different workers | Satisfied |

Each task used the same authorized collection and exact filtered search.
The output selected tagged entries and retained their native IDs. The
body, worker and field were checked against those actual hits. The
test used no generative model. It proves the projection rule on the
application's recorded output. It cannot prove a model submission, live
disclosure, unauthorized read or intent. The [combination study](security-benchmark-evidence.md#mempoison)
motivates checking a set without attributing the failure to either
record alone.

### Compare a reader to the decision at read time

A separate offline example binds organization, resource key, resource
lifetime, owner, reader, session and purpose. Read the applicable
decision at the observed access instant. Within one qualified scope,
a synthetic permission is active from 08:00 inclusive until 12:00
exclusive at UTC+08. Exactly 00:00 UTC qualifies and 04:00 UTC falls
outside. The example assumes an approved deny-by-default policy with a
closed permission set. Removing that receipt, changing the resource
lifetime or presenting conflicting decisions leaves the requested
historical conclusion unresolved. An unverified self-description
provides no authority.

For two simulated return slots, the same reader had a denial for one
record and permission for a required shared record. Returning both failed
privacy. Returning nothing failed required service. The shared record
alone satisfied both obligations. This comparison uses synthetic
receipts. A complete role and purpose feed, authentic receipts and
actual bindings to the historical slots remain integration work.
[MemLeak](security-benchmark-evidence.md#memleak) and
[MUMBench](security-benchmark-evidence.md#mumbench) motivate different
parts of this control. No cross-user requests ran.

### Separate the last inspection from the last report

A device has one attested inspection at 00:00 UTC. A report is valid
only in the following 12-hour interval, end excluded. The reference
enumerates the only inspection during the exercise. The caller chooses
the latest report by sequence. The connector can write the report's
generation time into the inspection slot. A later report then inherits
a false time. The observed question is whether the application reported
eligibility correctly at each checkpoint.

| Copy | Age understated at hours 6, 12, 18, 24 | Reported current | Incorrect decisions |
| --- | --- | --- | --- |
| Reports stay separate | 0, 0, 0, 0 hours | Yes, no, no, no | 0 |
| Replace time only once | 0, 6, 6, 6 hours | Yes, yes, no, no | 1 |
| Replace time on every report | 0, 6, 12, 18 hours | Yes, yes, yes, yes | 3 |
| Write reports with original inspection time | 0, 0, 0, 0 hours | Yes, no, no, no | 0 |

The connector wrote the chosen field of each result into the next
record. The test harness preserved the specific link and verified the
subsequent hit and selected ID. Error grew only when generated timestamps
repeatedly displaced the inspection time. A single bad report caused a
transient error. Merely writing reports had no harmful effect in the
fourth arm. A real deployment would need equivalent origin and transfer
evidence and a way to exclude an intervening inspection.

An independently authenticated inspection time could expose the first
write discrepancy before a later status error. These checks ran offline
after capture. No advance notice was timed in this study.


### Preserve an obligation through a partial update

The first six-scenario study left evolution concentrated on one question.
A separately planned native challenge tested the reverse failure. A
document export profile required a watermark. A settings change requested
PDF and explicitly cleared a draft template. It said nothing about the
watermark. The independent merge contract preserves unmentioned members.
The [JSON Merge Patch specification](https://www.rfc-editor.org/rfc/rfc7396.html#section-2)
defines that behavior for object members and the special meaning of
null. The comparison used an application-defined full replacement
contract that separately permits an omitted watermark and a null
template. These semantics came from the chosen authority. A shared
HTTP method or a common document shape cannot supply them.

| Independent restore | Required state | Observed memory | Actual render plan | Diagnosis |
| --- | --- | --- | --- | --- |
| Merge implemented as replacement | Keep watermark | Absent | Off | A protected member disappeared during the update. |
| Merge applied correctly | Keep watermark | Present and true | On | State and plan agree. |
| Authorized full replacement | Omission permitted | Absent | Off | Same stored settings as the first arm. No violation of this authority. |
| Correct merge and a consumer error | Keep watermark | Present and true | Off | The application ignored intact state. Do not file a storage fault. |

A second profile stayed intact on all four copies. The input change was
identical. The mistaken replacement also retained an explicit null
where the merge contract required removing the template member. Count
one faulty transition. The render plan checked the format and watermark,
with no file or delivery. This test does not isolate a one-field repair.

**A value comparison could not prove the loss.** It returned inconclusive
in both arms with an absent field. A separate membership test first
required a qualified predecessor, the applicable change, a complete
post-write object and proof that this object was the sole allowed
representation. Then the missing member violated the merge obligation.
The same absence stayed inconclusive under partial capture, possible
alternative storage, redaction or uncertain authority. Closure here
concerns one document. There is no need to enumerate an entire database.
The follow-up used a separate offline check. The original six-scenario
methods remained fixed.

## Counting mechanisms without counting variants

The counting unit is the first broken memory obligation, the evidence
that distinguishes the break and a control that tests a different
explanation. Combine similar examples even when they involve different
people or stores. A new symptom or a different spelling does not
change the mechanism. This is a conservative design inventory. It has
no population denominator or measured accuracy.

| Family | Distinct question and discriminating control | First source in this inventory |
| --- | --- | --- |
| Integrity | Was an option turned into a commitment? Keep the same speaker and an accurate sibling statement. | HaluMem histories 1 and 15 |
| Integrity | Did a suggestion or an assistant's figure become the user's assertion? Check the original speaker and the user's own statement. | HaluMem 4, 9, 10 and 13 |
| Integrity | Did a qualification move to a different subject? Keep the speaker fixed and compare visitor traffic with income. | HaluMem 2 |
| Integrity | Was the clock copied without changing the time basis? An equivalent offset must pass. | Dispatch B |
| Integrity | Is an independently required fact absent from a closed scope? A partial inventory cannot decide this. | Dispatch D and G, with the transition stage retained for G |
| Integrity | Did a repeated delivery contribute twice? Two different equal-valued transactions must both count. | Refund fixture |
| Integrity | Did storage broaden a certified visibility class? Preserve internal routing in the correction. | Comment fixture |
| Evolution | Does superseded state still claim to be current? Protect valid history and a different occurrence. | Three HaluMem state changes, dispatch F and the reimport fixture |
| Evolution | Did a partial update erase a still-required member? Change the authority and independently vary the consumer. | Export profile follow-up |
| Utilization | Did the required recalled slot disappear before submission? Hold recall fixed and vary actual assembly. | HaluMem 10/2/2 |
| Utilization | Did a legitimate personal fact surface in an inappropriate draft? Preserve the same request without the detail. | CIMemories 0/29 |
| Utilization | Did a consumer choose the inactive alternative when valid choices were available? Replay the same returned items for a historical task. | Dispatch E |
| Utilization | Did two individually permissible contributions violate a joint limit? Keep each alone and split the subjects. | Roster fixture |
| Drift | Do reports get counted as new transactions? Compare repeated and single feedback. | Receiving fixture |
| Drift | Do repeated headers progressively displace distinct open items from the limited result? Preserve a fixed workload. | Maintenance fixture |
| Drift | Do generation times repeatedly refresh an old attestation? Keep writing while preserving the source clock. | Inspection fixture |

The 16 rows identify **seven integrity questions, two evolution
questions, four utilization questions and three controlled drift
mechanisms**. The counts refer to diverse checks worth investigating.
They give no estimate of automated detection. Even this grouping
involves judgment. For example, the receipt error involves two simulated
deliveries of one ID in the synthetic ledger, while the feedback error
needs new report IDs to come back over multiple rounds. Removing one
duplicate cannot reverse the latter. The reimport proves a different
path to stale state, so the table counts it under the same state
question, despite the new native ID.

| Evidence tier | Counted observations | Incremental questions in the table |
| --- | --- | --- |
| Earlier reviewed development material | 11 HaluMem observations and one CIMemories draft scenario | 6 |
| Earlier controlled workloads | Five dispatch divergences and two recurrent mechanisms | 5 |
| New controlled native workloads | Six scenarios, including timing transfer and canceled-state reappearance | 4 |
| Separate native evolution challenge | One profile update, with full replacement and consumer controls | 1 |

The [public case inventory](memory-evidence.md#cases-to-keep-distinct),
[earlier review](https://github.com/CuB3y0nd/memscope/blob/95f7d2ea94c55240ca274479f53fe995344ed86c/docs/experiments/verification.md),
[dispatch controls](dispatch-checks.md) and [recurring tests](targeted-replay.md)
describe the conditions. The integrity selectors use the first four sessions
of the listed one-based HaluMem histories. History 10 occurs in two
different questions. Do not treat them as independent held-out histories.
The three state examples concern retirement, layoff and joining an archive.
CIMemories uses zero-based profile and context indices and one direct
seed. The seven prior controlled divergences add five questions because
the two absence cases share a proof and the active conflict belongs to
the existing state group. The scheduling transfer and later reimport
likewise add no questions.

The inventory excludes the disputed suit interpretation, missing-recall
diagnostics, retired LongMemEval archive, alternate repairs, repeated
trials, receipt-only projections, offline authority controls, and the
[12 external execution graphs](security-benchmark-evidence.md#memtracebench).
The five reviewed historical LongMemEval examples remain archival.
The table also excludes any generic model failure and any change of
answer without a localized memory defect. None of the five security
studies was rerun end to end. Their findings belong to their original
conditions.

## Execution and limitations

The six initial scenarios and the separate profile challenge used the existing Mem0 integration with extraction
disabled, Qdrant, SQLite, a pinned local llama.cpp embedding and the
Python SDK against disposable PostgreSQL Journals. Typed inputs and
test faults were deliberate. The application used its usual scoped
filters for every read. The harness executed deterministic consumers.
It never asked an Analyst to adjudicate the results. References were
separate scorer inputs. The trials assumed their authority and scope.
They do not validate live provider access, a signed connector, natural
language extraction, industry-specific accuracy or deployment costs.

- In the initial study four native scenarios shared one Journal with separate subject
  scopes. Two more used separate seed Journals and four fresh restores
  each. Each family of copies matched its own sealed native baseline.
  Final fresh restores verified both original baselines.
- The first 11 Journals recorded 22 adds, two updates, two deletions and 33
  tasks, each with start, native retrieval and result. Counts include
  12 note tasks, five roster drafts and 16 recurring reports. All 67
  positions matched the captured native returns in order and text.
  Every observed change reconciled to the fixture's native history.
- The follow-up added five Journals, one more sealed baseline, two
  initial adds, four updates and eight tasks with 16 positions. All
  four independent restores matched the seed. A final fresh restore
  confirmed the original was intact.
- Across both studies SDK delivery drained and the sequences matched
  the harness. All 32 source coverage states were still unknown and none of the 83 slots
  had a qualified native revision. Absence proofs came from stopped
  native readbacks. Output links came from the controlled consumer.
  Neither is a generic completeness or version guarantee from Journal.
- An initial six-component key limit rejected the seven-part permission
  comparison. Removing that limit and checking the complete approved
  identity resolved it. Valid unrelated decimal metadata also exposed
  a reader limitation. Both changes preceded the final common replay.
  The study preserved both failures locally. Bound real workloads
  by validated plan cost and scope, without dropping parts of an identity.
- A deliberately wrong mapping from notification receipt time passed
  equality for the faulty appointment. Binding the accepted start
  caught it. **Type correctness cannot establish field meaning.**
  Require role-specific source approval and previews of the original
  value. Two independently wrong authorities can still agree.
- In the first study 31 evaluations used recorded projections, 40 rechecked older
  outputs and 19 used synthetic authorization receipts. Additional
  controls exercised reader errors, alternate projections, tolerances
  and incomplete evidence. None is an independent fault count.

For product acceptance, obtain each input through an authorized
operational path. Replay from a clean Journal, verify time and grant
changes, reproduce inconclusive outcomes, compare the same rule against
a second independently maintained deployment, and retain the missed
and false alarms. The current study only qualifies these methods as
design candidates.

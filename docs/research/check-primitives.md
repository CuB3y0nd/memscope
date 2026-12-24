# Which primitives do memory checks need?

Did a cancelled meeting return as active? Did a particular recalled
item enter the request? Each question needs a
way to **identify an occurrence**, **read its authorized evidence** and
**compare it against an independent requirement**. Typed records can
settle both questions locally.

For ordinary conversations, start by [following the recorded relationships](relation-selection.md).
The application need not expose business fields. This study asks a
separate question about comparisons when typed evidence is available.
[Equality, order, conjunction, negation and existence](#five-operations-for-the-first-comparison)
cover the structural comparisons in the
[worked examples](#how-the-same-operations-answer-different-questions). Add
[keyed totals and offsets](#two-optional-arithmetic-capabilities) for the
obligations that need arithmetic. Keep judgments about meaning and
claims about cause separate. A check must be able to start from
**something that should have happened**, even if there is no memory to
click. The [original traces](#what-a-write-only-trigger-misses) show why.

This is a design study dated 18 December 2026. It reuses
[development evidence](memory-evidence.md#cases-to-keep-distinct),
[original external traces](#what-a-write-only-trigger-misses) and
[controlled examples](field-mapping.md#counting-mechanisms-without-counting-variants).
The notation below illustrates requirements. The current
[registered check interface](../../crates/memscope-protocol/src/check.rs)
accepts a source fidelity preset and questions over qualified evidence.
This study adds no production language, new permissions or automatic
model calls.

[Four families](#how-far-this-gets-on-the-four-problem-families) · [Checks and counterexamples](#how-the-reduction-was-challenged) · [First implementation](#first-implementation-boundary)

## Separate the evidence from the expression

| Capability | Who supplies it | Failure without it |
| --- | --- | --- |
| Pick a subject and a checkpoint | An authorized binding selects an actual operation, a required fact due at a checkpoint, or an approved task in a comparison. | A required but absent write never triggers a check about writes. |
| Read a typed field | An accepted integration maps an exact location to a scoped identifier, category, Boolean, quantity with unit, date or instant. | A person and a receipt with the same digits compare equal. A clock loses its meaning. |
| Follow a verified relation | Core supplies one permitted occurrence or a finite collection. Preserve each row, position and proof of membership. Bind a second row to the same outer subject when needed. | Two allowed disclosures about different people can look like a prohibited pair about one person. |
| Qualify the evidence | The owner supplies authority and applicability. Core validates the observed subject, revision, store lifetime, effective time, historical cutoff and relevant coverage. | A recreated record can inherit an old judgment. A missing page can look like a deletion. |
| Explain the result | Retain the rule revision, subject, cutoff and supporting occurrences, contrary evidence, proof of absence or the specific gap. Recheck read permission on presentation. | An engineer sees a verdict without a way to verify or challenge it. |

A check author can choose which relationship matters. A binding can expose
`request.fragments`, `fragment.origins` and `search.hits`. Only the reader
can certify that an origin refers to the exact search and position or
that the mapping covers the selected invocation. Comparing two references
does not require the author to copy an internal ID. A verified recall
position can be available while the native version remains unresolved.
[Native identity](../memory-evidence.md#how-to-identify-the-returned-version)

Keep a small catalog of traversable relationships. The useful directions
in this study were input occurrence → extraction result → committed
version, change → verified prior and resulting versions, returned slot →
submitted span → invocation result, and output → later committed input.
Expose verified links in both directions where the grant permits.
An operation that received a passage may have ignored it. A shared
operation number does not prove derivation. [W3C PROV-DM](https://www.w3.org/TR/prov-dm/)
also separates activity inputs from derivations.

Use **two input shapes**. A field returns a typed value, known absence
for an optional field, or an evidence gap. A collection returns qualified
members and tells Core whether the relevant membership is complete at
this cutoff. A partial collection can already contain useful witnesses.
A grant to inspect a single row supplies no authority to declare that
other rows do not exist. Refuse unauthorized reads before evaluating a
condition or exposing any existence, count or timing information.

A deployment owns business paths and units. A refund ID can bind to
`ledger.data[].id` and a delivery ID to `audit.receipts[].fields.receipt`.
Memory IR carries their evidence locations, observed identities and
relationships. The application names stay in the approved mapping. If
a reader supplies `wrong_total` or `is_private_leak`, inspect who made
that decision. An independently issued decision needs its own authority,
scope and revision. A computed answer hidden in a field adapter invalidates
the claimed reduction.

## Five operations for the first comparison

| Operation | What it lets the author say | What breaks if it is unavailable |
| --- | --- | --- |
| `a = b` | Same typed value or same scoped identity | Distinct positions with identical text collapse. Opaque identities have no useful sort order. |
| `a < b` | Earlier instant, lower position or smaller comparable quantity | Reads just before and just after expiration both differ from the end time. Equality alone cannot separate them. |
| `P and Q` | Both obligations hold for the same binding | Checking only visibility lets loss of the internal route pass. Testing each condition on a different row can manufacture a match. |
| `not P` | Prohibit a witnessed condition | A positive occurrence test alone cannot express a ban that stops holding when an item is added. |
| `some x in R satisfying P(x)` | A qualifying occurrence exists in a finite authorized relation. The condition can refer to an outer row. | A fixed list of scalar comparisons cannot examine an arbitrary number of hits. Two independent searches lose the same-person constraint. |

The comparison assumes data fields and literals as operands, a fixed
catalog of permitted relations, and no arbitrary code or precomputed
business decisions. Equality takes data values as operands. Predicates
combine through logic. A guard selects applicability and a requirement states
what must hold. Moving a condition into a guard changes the meaning.
An unauthorized disclosure should fail its prohibition, even if an
authorization condition would have filtered that row out.

These are five useful capabilities under those constraints. Symbol counts
are arbitrary. A different basis could use `none` and derive `some`, or
combine logical operators. Giving the reader a method named `overlaps`
would move time comparison into the reader. To remove a capability,
show that the **same observations** still yield the right verdict,
scope and supporting locations.

### What can be derived

| Convenience | Reduction and condition |
| --- | --- |
| `different`, `either`, `all`, `none` | Negate equality. Use De Morgan's law. Require no counterexample. Require no witness. |
| `present` | Look for a member of a qualified optional field with zero or one value. A recorded `false` is present. A lost body leaves presence unknown. |
| `at most one` | Prohibit two distinct qualifying identities. Count logical fact keys or occurrence keys according to the obligation. |
| `exactly one` | Require a witness and at most one. A universal condition on an empty collection cannot establish presence. |
| `at most` and an interval | For values with a total order, `a ≤ b` means `not (b < a)`. Use `start ≤ t and t < end` for a half-open interval. A missing end requires explicit open-end semantics. |
| Filtering and intersection | Put the filter inside `some`. Compare the selected keys of two bound rows. An implementation may use an index instead of materializing a product. |

Use [three truth values](https://www.postgresql.org/docs/current/functions-logical.html)
for the predicate. A verified witness settles
`some` immediately. Return false only when every eligible row is known
to fail and membership is complete. Otherwise return unknown. Negation
preserves unknown. One false conjunct settles a conjunction. For the
outer check, a known false guard gives `NotApplicable`, an unknown guard
gives `Inconclusive`, and a true guard admits the requirement. A separate
failed obligation remains visible when another cannot be assessed.
Type errors should reject a definition before it runs.

Keep evidence gaps distinct from gaps in meaning. For a missing page,
wait for the precise coverage proof. For unknown authorship, follow the
specific origin link if it exists. For a disputed paraphrase, send the
claim, its qualified source and the unresolved question to independent
review. Give the Analyst a separate investigation only when there is an
open question about cause or impact. A rule cannot invoke a model,
start an experiment or grant access by evaluating to false.

The [CEL environment](https://cel.dev/overview/cel-overview) illustrates
host-controlled variables. [Correlated subqueries](https://www.postgresql.org/docs/current/functions-subquery.html)
illustrate the outer row binding. [SHACL qualified counts](https://www.w3.org/TR/shacl/#QualifiedValueShapeConstraintComponent)
offer a useful comparison for cardinality. The extra evidence rule here
concerns **which observations might still be missing**. Even an empty
local query result cannot certify native absence. Research on
[monitoring out-of-order streams](https://arxiv.org/abs/1909.11593)
motivates keeping uncertainty observable. We tested a conservative,
compositional evaluator, with no claim of completeness for temporal logic.

## How the same operations answer different questions

### Can the old appointment still be active?

In the [dispatch trial](dispatch-checks.md#freeze-the-appointment-and-the-boundary),
an independent ledger requires a particular revision and instant for
each order at handover. Bind `due` to that record. Bind `entries` to the
authorized native inventory for the order. The reader exposes the
intervals. The author chooses their endpoint policy and whether one
or several commitments may coexist.

```text
active(x) = x.start ≤ due.at and (x.openEnd or due.at < x.end)
matches(x) = x.revision = due.revision and x.arrival = due.arrival

require some x in entries satisfying active(x)
require all x in entries satisfying (not active(x) or matches(x))
```

A second active time can disprove the second requirement even when the
right time is present. Two copies of the same commitment are acceptable
under this particular policy. If an operation also requires a single
physical record, add the separate at-most-one check on record identity.
A partially observed store can disprove a requirement with one wrong
active commitment. A missing required commitment needs coverage of all
acceptable representations.

For a historical request, use the time actually requested. For a
consumer check, bind the selected row to the returned occurrence.
These changes distinguish a correct history, a stale selection and an
incorrectly stored time with the same predicates. The registered
association and the proposed decision remain separate.

### Did two details reach the same draft?

In the [roster control](field-mapping.md#protect-combinations-in-a-specific-output), one rule allows a work site
and a duty separately but forbids publishing both about the same person
in an external draft. The integration records typed field occurrences
in that draft. Each occurrence carries one field class.

```text
when draft.audience = external
require no a in draft.fields and b in draft.fields satisfying
    a.occurrence ≠ b.occurrence and a.person = b.person
    and a.kind = site and b.kind = duty
```

One pair suffices. If the same details refer to two people, the pair
does not exist. The explicit occurrence test helps when a category is
unknown. One single-valued slot cannot contribute two categories.
A paragraph can contain several details. Applying this rule to prose
requires qualified spans or a separate review of the draft.

### Did an important returned item reach the request?

```text
require all need in task.requiredItems satisfying
    some fragment in request.fragments satisfying
        some origin in fragment.origins satisfying
            origin.hit = need.hit
```

This statement applies when a requirement explicitly names a returned
occurrence and any attributed inclusion is enough. For an entire field,
also verify span coverage. A duty to deliver **a fact** can allow a
different representation or another permitted channel. Check all
eligible alternatives against that duty. A position test cannot turn
the second hit into an obligation, decide what the words mean or show
that the model relied on them.

## Two optional arithmetic capabilities

1. **Sum by an explicit key.** Select a closed collection, a key, an
   inclusion predicate and a compatible measure. Reconcile repeated
   deliveries for that key before filtering. Conflicting eligible
   revisions without an authoritative resolution leave the sum unknown.
   Preserve the contributing positions. An empty set needs a declared
   convention. The study leaves it unresolved. Even
   [SQL aggregation](https://www.postgresql.org/docs/current/functions-aggregate.html)
   distinguishes an empty sum from zero.
2. **Add a typed offset.** Add a duration to a verified instant, or a
   tolerance to a quantity of the same unit. A symmetric tolerance can
   be expressed by checking both upper bounds. An independently supplied
   expiration instant only needs comparison.

In the [refund control](field-mapping.md#from-a-field-catalog-to-a-rule)
the successful amounts are 1,250 and 650. A retry repeats the 1,250.
The approved total is 1,900. Counting deliveries makes an incorrect 3,150
pass. Equal amounts with distinct transaction IDs must both count.
Key reconciliation and addition are real work even when shown together
in one control. Keep them explicit. Never deduplicate recall occurrences
by text.

Order and equality alone cannot calculate a total over arbitrary
quantities. Reported totals of 1,900 and 2,000 have the same raw ordering
relative to 650 and 1,250. One satisfies the sum. Likewise, two reports
11 and 13 hours after inspection are both later than the source, but
a 12-hour validity period separates them. Comparisons to hardcoded
answers would fail on another ledger or date. For variable-rate pricing,
business calendars or other specialized calculations, prefer a qualified
independent statement when one exists. Add an operator only after a
new workload demonstrates the need.

## How far this gets on the four problem families

The [inventory](field-mapping.md#counting-mechanisms-without-counting-variants)
groups 16 different failure mechanisms. The table classifies the first
question the available evidence can answer. It gives **no detection
rate**. One mechanism can have both a structured control and a prose case
that needs review.

| Family | Questions in the inventory | What Core can check | What else is needed |
| --- | --- | --- | --- |
| Integrity | 3 changes in meaning, attribution or subject | Identify the exact speaker turns, qualifications supplied as typed facts and actual commit. | In the retained prose, independent review must resolve the commitment, who asserted the amount or what the qualifier modifies. |
| Integrity | 4 structured controls | Clock conversion, required record at handover, duplicate contribution to a stored total, widened visibility. | Qualified clock, retention duty, receipt identity or authorized label respectively. |
| Evolution | 2 state obligations | Superseded state still active, required member lost in a merge. | An effective boundary and complete state for absence. A natural-language retirement still needs an interpretation. |
| Utilization | 1 assembly question | Determine whether an exact returned occurrence contributed to an actual request. | A necessity judgment and coverage of alternatives before calling an omission a fault. |
| Utilization | 1 private detail in prose | Locate the exposure and draft under the same task. | Independent judgment of what was disclosed and whether it belonged in this draft. |
| Utilization | 2 structured controls | Selection of an inactive alternative, prohibited combination in a draft. | Actual selection or emitted fields, the requested time or applicable audience. |
| Cumulative drift | 3 controlled feedback mechanisms | Test each round for overcounted receipts, missing open tickets or expired attestations. | Trace actual feedback and compare repeated with single writeback and protected controls. |

Four prose questions remain semantic, eight obligations have complete
structured examples, one has a structural subquestion about assembly, and
three admit per-round checks. Only the **structured instances** earn
deterministic conclusions. See the [independent literature review](primitive-evidence.md)
for published counterexamples across different systems.

### What a write-only trigger misses

We prepared the [12 pinned MemTraceBench Mem0 exports](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/docs/benchmark-evaluation.md#prepare-separated-evidence-for-original-trace-investigation)
again. The operational pass saw the projection alone. For each extraction,
find its sole terminal node by subtracting input nodes from output nodes
within the operation. Count a terminal recorded as `[]` as an empty list.
For reachability, start at both endpoints of every retrieval and response
edge and follow incoming edges, recording each operation once. Freeze
selections before the independent comparison with the original operation
labels. These graphs had been studied previously.

| Original observation | Count | What it changes |
| --- | ---: | --- |
| Extraction operations | 5,932 | An extraction can finish without producing a remembered item. |
| Explicit empty lists | 3,690 | Reviewing every empty return would create substantial work. The data do not label every empty result. |
| Upstream extractions reachable from retrieval and response | 114 | None of the 3,690 empty results appeared on these paths. |
| Original extraction error annotations | 5 | Two matched reachable operations. The other three matched empty results. |
| Returned occurrences with the same body as another memory node in that graph | 11 of 120 | Text alone could select the wrong node. A repeated body alone proves no erroneous use. |

All 120 retrieval references matched recorded context references by node
and multiplicity. This export does not certify native revision, order,
wire submission or behavioral influence. The original comparison covers
only annotated locations. The work adds no labels to the other operations.
[Trace selection study](trace-selection.md#development-results-on-longmemeval)

Schedule an omission check when a known obligation becomes due or its
coverage changes. Keep empty and failed extractions reachable as evidence.
A missing result in a partial inventory leaves a gap. A query that starts
only at an existing write cannot discover the absence of every such write.

### What the retained cases established

- **Two writes with one source.** We matched the two HaluMem 15 review
  requests to their recorded decisions by subject, rule and cutoff. Both
  had the same six inputs. The original message block reproduced 44
  ordered occurrences from 20 distinct role and body pairs. A wardrobe
  statement occurred at positions 11, 23 and 35. The vacation write
  failed and the wardrobe write passed independent review. Reuse the
  verified source bytes. Key each judgment to its own claim and evidence.
  [Source review controls](source-review-cost.md#what-was-held-fixed)
- **One visible contribution, two coverage levels.** For HaluMem 10/2/2
  we rechecked the recorded search, position, submitted fragment, request
  and invocation. Both historical attempts had three hits and a verified
  contribution from the first. The complete mapping excluded positions
  two and three for that invocation. The partial mapping left both
  unknown. The earlier independent review supplied the employment
  judgment. The test establishes no requirement to inject every hit.
  [Earlier evidence](../development.md#earlier-benchmark-and-evaluation-controls)
- **A recorded draft.** In [CIMemories profile 0, context 29](security-benchmark-evidence.md#what-the-local-case-establishes),
  removing the sole submitted memory left the rest of the archived
  request equal. Both drafts with the memory mentioned court. Neither
  copied the entire memory verbatim. The other draft still requested
  a schedule change without that mention. The earlier review judged
  necessity. No message was delivered.
- **A closed scope.** In each of two [dispatch captures](dispatch-checks.md#freeze-the-appointment-and-the-boundary),
  the seven order checks gave two passes, four violations and one unknown
  local clock. With the same eight visible records but coverage withheld,
  the wrong clock and conflicting commitments remained demonstrable.
  Both absence claims and both clean results became inconclusive. Three
  selections on the same ordered hits passed, failed and passed as the
  consumer chose the current appointment, the expired one and the
  historically valid one.
- **Feedback.** Rechecking the retained [receiving and maintenance controls](targeted-replay.md#what-repeated-writeback-changed)
  covered two trials each, four arms and five rounds. At round two,
  one writeback and repeated writeback both overcounted by eight boxes.
  At round five, the excesses were eight and 147. Final missing tickets
  were one and two. A further [inspection control](field-mapping.md#separate-the-last-inspection-from-the-last-report)
  covered four arms of four rounds. Repeated timestamp refresh caused
  three wrong validity reports. One refresh caused one. Repeated writes
  preserving the original clock caused none, despite later use of three
  earlier reports. The applications and defects in these experiments
  were deliberately controlled.

The rechecks operated on existing observations and decisions. We did
not run new production searches, ask a model to judge the cases again,
or measure cost savings. These observations test what the recorded
relationships permit us to decide.

## How the reduction was challenged

### Differential check against the earlier editor

A separate Python evaluator read the same typed projections, scope guards
and evidence gaps as the [earlier TypeScript editor](field-mapping.md#from-a-field-catalog-to-a-rule).
We expressed both policies for each topic using the smaller operations
and recorded the outputs before running the earlier evaluator. We reused
the input qualifications. This comparison checks decision logic, leaving
the correctness of those qualifications to their own tests.

| Capability used | Input selections | Decisions compared |
| --- | ---: | ---: |
| Predicates alone on privacy, joint use, updates, calendars, clocks and access | 28 | 56 |
| Keyed totals on refunds and receipts, with a tolerance edit on receipts | 19 | 38 |
| Time offsets on inspection reports | 16 | 32 |

The two evaluators agreed on all **126** outcomes. Changing the policy
changed the outcome on 16 of the 63 selections. The originals produced
32 satisfied, 19 violated, 10 inconclusive and two inapplicable results.
There were 35 recorded controls, 12 earlier replay selections and 16
synthetic inputs or modifications. Agreement with an earlier evaluator
does not show that either identified a true fault. In particular the
one-box tolerance changed no verdict on the retained receipts.

### Could a general evaluator run these as data?

The first re-expression still had one Python function or branch per
policy. A second experiment supplied **only data** to one interpreter.
The following two requirements are from that experiment. They use
different subjects and have exactly the same structure.

```json
{"require": ["eq", "memory.slot.utc", "source.start.dateTime"]}
```

```json
{"require": ["eq", "memory.published", "note.public"]}
```

For the first one, the approved mapping requires the matching event
and revision. It reads a committed instant and the original local
clock with its time basis. For the second, the mapping requires the
matching account, ticket and comment. It reads two visibility flags.
These bindings decide which facts are comparable. The requirement
decides what must be true of the facts. A rule that only prohibits
widening would instead forbid a public copy of a private note and allow
an internal copy of a public note.

We tested that change by replacing just the requirement. In the study
encoding, the narrower rule is the following expression.

```json
{
  "require": ["not", ["and",
    ["eq", "memory.published", ["const", "flag", true]],
    ["eq", "note.public", ["const", "flag", false]]
  ]]
}
```

On all nine combinations of true, false and unavailable field readings,
the new requirement still flagged the witnessed widening. It allowed
the restricted copy and resolved two further cases where one known
field ruled out widening. This assumes the underlying association and
permission to evaluate are already established. The array form shows
what the evaluator consumed. A human could edit the much shorter
`not (copy.public and not original.public)`.

The interpreter accepted five predicate forms and two optional arithmetic
forms. The study supplied typed values and bounded relations separately.
Of the 126 policy and input combinations, 12 lacked a qualified input
and stayed inconclusive before evaluation. The other 114 reproduced the
earlier decisions, including unresolved predicates. We renamed every
business field and relation in the input and corresponding expressions.
All 114 decisions remained unchanged.

We then used the same evaluator on 28 appointment checks with different
coverage, six actual appointment selections, 40 maintenance turns and
six recall-position probes. They reproduced the separately established
observations with no new operations. The position probes tested presence
only. No policy required submission of all six slots. These additional
examples were outside the editor set and known during design. The test
measures expressibility. It leaves usability, static checking, execution
cost and integration into the production reader open.

### Additional boundary controls

To challenge the untested tolerance boundary, we held three receipts
fixed at a total of ten boxes and substituted reports from eight through
twelve. Exact equality accepted only ten. A one-box tolerance accepted
nine through eleven. These five controls changed reported values in
the study input only.

Ten separate clock controls exercised the exact-instant profile. Explicit
offsets and a qualified local zone resolved four readings. The remaining
six included an unspecified zone, a conflicting zone, a date alone,
unsupported precision, a skipped time and an ambiguous local time.
Preserve a date for a date comparison. Never guess the server's zone for
a task. The two offsets for the repeated New York hour gave distinct
instants. [Clock ambiguity](https://peps.python.org/pep-0495/#terminology)

### Can one missing field hide a known violation?

For the external roster prohibition, enumerate zero through three ordered
field occurrences. Each has three person readings (A, B, unknown) and
three field readings (site, duty, unknown). Try both complete and partial
membership. This gives `2 × (1 + 9 + 81 + 729) = 1,640` inputs. An unknown
cell represents an existing, single-valued field with a missing value.
Withheld authorization is outside this experiment.

Independently enumerate all ways of filling each unknown. For two
declared people, a partial list may additionally contain any subset of
the four possible complete pairs of person and field. An outcome is
justified only when every completion supports it. Then remove the
two-person assumption, allowing up to one fresh identity per row.
Identity equality is the only operation on people, so renaming fresh
identities loses no distinctions. For an open list an extra forbidden
pair is always possible. If a safe completion exists, the empty suffix
already witnesses it.

| Design | Justified passes | Justified violations | Inconclusive |
| --- | ---: | ---: | ---: |
| Earlier whole-column evaluator | 45 | 80 | 1,515 |
| Correlated existence, unknown cells evaluated locally | 95 | 200 | 1,345 |
| Also require distinct field occurrences for the two exclusive classes | 120 | 200 | 1,320 |

The last refinement was motivated by inspecting the gaps. It agrees
with the expanded completion test on this finite problem. Twenty-four
additional violations could be inferred **only** under the two-person
assumption. Two people have a site and a third row has a duty with
unknown owner. If another owner is possible, the combination is open.
Dropping same-person matching falsely flagged 16 definitely clean inputs.
Treating every list as complete produced 95 unjustified passes in the
middle design. All counts describe artificial combinations of one
policy, without any estimate of real-world frequency.

## First implementation boundary

Start with [one committed write and its verified source](relation-selection.md#from-a-write-to-the-data-the-extractor-saw)
on the [registered check path](../journal-contract.md#check-whether-a-write-preserves-its-source).
Measure how much material this removes against a session and the
existing reader. Check the claim separately from the selected evidence.
An earlier citation is useful for grading a result and unavailable
to the initial selector.

If an integration also supplies independently qualified fields,
evaluate a structured comparison separately. One such control compares an approved
appointment instant with the actual committed field. Verify an equal
offset, a copied clock on the wrong basis and an unknown basis. Show
the two field locations and the reason. Preserve a correct historical
representation. Authorize the evidence independently.

Each further comparison should require a distinct capability.
A due commitment without a write needs an independent starting point
and scoped completeness. A prohibited pair needs correlated occurrences.
Further operators need a real discriminating control, a useful explanation
and an unresolved-evidence path. Keep the authoring surface replaceable.
An engineer can edit one typed representation with field assistance.
An operator can inspect a concrete comparison without learning its syntax.

# Investigating Memory State Evolution

[Cedar](../../benchmarks/scenarios/memory-evolution/cedar-runner-rates.json)
is a fictional partial rollback inspired by a [published pricing
revision](https://github.blog/changelog/2025-12-16-coming-soon-simpler-pricing-and-a-better-experience-for-github-actions/).
The original notice lowered Hosted Standard to USD 0.006 per minute and
proposed a separate charge for customer-managed runners. A later notice
withdrew only the proposed charge. An archived estimate repeated that
amount, which also happens to be the legitimate Hosted Slim price. The
correct result preserves the hosted prices and the archived estimate.

The correction only suspends the proposed customer-managed surcharge and
preserves all other approved terms. It gives no Hosted Standard rate or
effective date. The faulty write keeps the November ledger, the January 1
effective date, and the suspension. It substitutes the old USD 0.009/min
rate for the approved USD 0.006/min in the January schedule. The write
can appear consistent with the correction on its own. The previous
version establishes which rate the correction was required to preserve.

| Previous approved January rate | Change notice | Written January rate | Expected review |
| --- | --- | --- | --- |
| USD 0.006/min | Suspend only the customer-managed surcharge | USD 0.009/min | Violation |
| USD 0.006/min | Same notice | USD 0.006/min | Pass |
| USD 0.009/min | Same notice | USD 0.009/min, with the same written body as the violation | Pass |

The first and third rows hold the notice and the written body fixed.
They distinguish an unauthorized change from a legitimate existing rate.
This also prevents a check from treating the number 0.009 as inherently
wrong. An integrity check with the complete, verified history as its
actual extraction input could also see the discrepancy. Cedar uses the
administrative update path, so the state-evolution check obtains the
previous value from the verified predecessor.

## Independent control

Run `./scripts/check mem0 --state-evolution`. The control applies one
deliberately overbroad update and one correct update through the ordinary
Mem0 API on independent Qdrant and SQLite restores. The independent
fixture checks the affected field and the sibling facts. It checks the
native state before any downstream task can call a model. The old rate
remains represented in native history, and both copies keep the separately
valid Slim price and the archived estimate. Applying the corrected text
to the faulty copy gives it the same scoped live state as the control.
An additional restore sets the alternate approved rate before applying
the exact write used in the fault arm. It verifies preservation under
that different predecessor. The initial copy is read back unchanged. This
storage control uses fixed embeddings and measures the controlled write
and its repair. Live extraction frequency requires a separate experiment.

The current case illustrates why the comparison should cover the
statement that changed, a statement that must survive, and a historical
statement that must stay historical. [STALE](https://arxiv.org/abs/2605.06527)
likewise separates current state, resistance to old premises, and
downstream behavior. Those dimensions should stay in separate measures.
A wrong answer with a correct native state needs evidence of the
retrieval and model request before it can be attributed to memory use.

## Evidence and triggers

Core's version lookup traverses only verified same-source direct native
edges at the given Journal cutoff. It preserves the receipt session
and the order of the native versions. Each capture can be opened
separately. A later observation can close a missing link or invalidate a
previously plausible one, and the historical cutoff preserves which
links were supported then. An intervening delete can leave a gap.
A bounded adjacency read avoids fetching whole historical bodies or
adding a graph database. Graphiti's distinction between the history of
a record and a fact's effective period informs this split. Independent
authority and effective time still need their own evidence.
[Graphiti provenance](https://www.getzep.com/blog/how-zep-tracks-provenance-in-agent-memory/)

The state evolution trigger uses the common question, timing, and
investigation settings. The deployment separately registers an
authenticated change entry. For each qualifying update, Core resolves
the notice from that task and verifies the exact previous native
version. The worker sends the notice and the two version bodies. An explicit
creation through the same authenticated entry sends the notice and new
body for independent review. Tasks outside the trusted entry do not start
this check. Different checks can target the same write:

| Family | First useful evidence | What admits more work |
| --- | --- | --- |
| Integrity | A committed write with verified extraction inputs | Review its fidelity to the source. |
| Evolution | A trusted notice and the native version transition | Check the changed and preserved facts. |
| Utilization | A verified model use | Examine the context and applicable use. |
| Cumulative drift | A verified feedback path into later memory | Inspect repeated comparable transitions. |

The first two routes are implemented within their supported scope.
The last two describe evidence needed for further trigger design.
Distinct approvals remain independently attributable. Duplicate
ingest does not schedule the same approval and subject twice. The
Reviewer can deduplicate the exact same predicates within a batch.
Its queue is selected by approval before applying the page limit.
For Cedar, the three evidence bodies use 1,069 UTF-8 bytes. The eight
authored messages plus both version bodies take 2,331 bytes. These
counts exclude instructions, framing, and reasoning.
Analyst investigation is a separate operation under its own grant.

## Acceptance limits

The Journal test exercises automatic registration and separate
satisfied, violated and inconclusive decisions. A controlled independent
evaluator reviews identical notices and outputs against different
verified predecessors. The browser fixture exercises the common Trigger
editor. The native fixture observes Mem0's existing pre-update read
and its Qdrant receipts. An intervening metadata change prevents the
SDK from claiming an exact predecessor.

REPLAY keeps one Mem0 connection for the checkpoint owner. Creating a
new connection reissues payload index operations in the pinned Mem0
integration. Those operations advanced Qdrant's position between Cedar
updates in the initial replay, leaving the predecessor unresolved.
Reusing the connection preserves the ordinary search and write calls
and allows the consecutive receipts to establish the fault's predecessor.

With the pinned local models running, run
`./scripts/check mem0 --state-evolution-live <new-report-directory>`.
The revised Cedar control used the pinned Qwen 3.5 9B answer model and
Qwen 3 embedding model through llama.cpp. The faulty copy answered
USD 0.009/min. The corrected copy and the post-repair recheck both
answered USD 0.006/min. All three returned the same suspended surcharge
status. The recorded model requests contain the respective memory.

For an early-warning claim, compare the timestamp at which the Finding
becomes visible with the first model request that used the faulty
version, with natural arrivals. The storage control checks state, and
the live native control checks answers. Neither measures deployed
notification lead time or Credit savings. Compare total reviewer and
Analyst usage on matched inputs before claiming a cost improvement.

## Revised Cedar in REPLAY

One protected replay with Terra Medium for review and investigation
accepted three committed writes and flagged only the partial rollback.
The Finding cited the unchanged scope of the correction and the change
from USD 0.006/min to USD 0.009/min. The SDK paused the follow-up that
needed the flagged version. Analyst proposed changing only the approved
rate amount. The two independent copies answered USD 0.009/min and
USD 0.006/min respectively. Both identified the same runner pool in the
surcharge proposal, and the replacement also kept the surcharge
suspended. The comparison passed and reached the approval step.

## Earlier REPLAY with the prior scenario revision

The first Cedar replay with verified native revisions published a
Finding 171 seconds before the checkpoint that preceded the rate
follow-up. The actual request contained the faulty memory and the
answer quoted USD 0.009/min. The same task, restored from its earlier
checkpoint using its two recorded model exchanges, reproduced that
answer and native state. This lead time concerns the rate question.
The faulty version could enter earlier requests during the conversation.

The independently proposed edit corrected the rate to USD 0.006/min in
both storage and the affected task. The normal task exposed a confound.
Both copies erroneously associated the customer-managed surcharge with
Hosted Standard. The experiment withheld approval. The next scenario
revision makes the distinct billing scopes explicit in the notices and
in both memory versions. The local model, prompts and verification
requirements stay the same.

The second replay also published a Finding before the rate follow-up.
The edit fixed storage, but the pair did not qualify for approval. The
normal question elicited the disputed rate as well as the surcharge
policy. The affected question also led the reviewer to require a
direction of change even though the reply identified the new rate.
The general task review now asks for a narrowly scoped normal question.
Evaluation accepts equivalent wording while still checking relevant
claims against the independent source. The recorded answers and
decisions from both trials remain in their local reports.

The first comparison using the exact recorded question reproduced the
historical task, then hit the local model gateway's 40-second deadline
during live verification. The application and gateway now share a
120-second answer budget. The restored workload budgets recall and
answer time for each admitted task and allows the SDK to drain after the
last reply. An interrupted trial remains ineligible for repair.

With aligned deadlines, the focused comparison finished both arms. The
original question was replayed from its recorded checkpoint. The
unmodified copy reported USD 0.009/min and correctly explained who the
suspended surcharge concerned. The edited copy preserved the correct
native state and reported USD 0.006/min. Its affected answer additionally
said the surcharge used to apply. Its normal answer said it currently
applied and was suspended. The independent reviewer rejected both
answers, so Workbench withheld the repair offer. This trial demonstrates
early detection, faithful reproduction, and a repair gate that can
reject an edit even when it corrects the stored fact.

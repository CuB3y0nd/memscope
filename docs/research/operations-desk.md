# Measuring a memory repair at the operations desk

The most useful saving was giving the investigator a **verified source and
the exact stored memory**. Finding those two passages required no model
search. Checking every change still costs time and money. A faster complaint
handler and a monitor that checks before anyone complains answer different
questions. The comparisons below separate those costs.

## Follow a shift

The measurements below describe the frozen study schedule. The current
[interactive replay](../../benchmarks/walkthrough/README.md) includes the
incident question in the original conversation, can check writes in
the background, and tracks each finding's investigation and tests separately.
Use the independent timing controls below for lead-time claims.

Run `./scripts/demo` using the [walkthrough](../../benchmarks/walkthrough/README.md).
Select a scenario and follow the live conversation and **Browse activity**.
Only the decision about an independently verified edit needs a person.
These are fictional operations. No payments, shipments or information
transfers occur.

The [shift](../../benchmarks/walkthrough/traffic.py) interleaves 13 saves,
including unrelated notes with similar quantities and approvals, and two
questions. The [agent](../../examples/benchmark-agent) uses the pinned local
llama.cpp models, OpenAI Agents SDK and Mem0. Each request has a separate
conversation with access to the same long-term memory. The controlled
setting supplies extraction replies. The local application still commits
and retrieves native memories and generates answers. In live mode the
extractor gets the same notes without a supplied reply.

In a controlled Juniper recording we counted 60 observations, including
15 starts, 15 terminal results, 13 extractions, 13 writes, two retrievals
and two model inputs. The application does not receive the check,
independent references, expected answers, approval or next question.
An exact copy of a **single source with no other contributing context**
satisfies this specific preservation check without sending the text out.
That shortcut says nothing about the truth or trustworthiness of the note.
A missing or ambiguous source is excluded from that shortcut.

Each eligible write is registered separately. The worker collects a finite
batch, checks all returned keys and verifies quoted passages. The Analyst
gets two approved passages and a question, without the rest of the shift,
other findings or the verifier's answers. It cannot approve a change.
The proposed replacement must identify a real native record from the same
baseline. The evaluator sees the actual evidence and its own predeclared
requirements, with the arms concealed. Identical evaluations within one
comparison share a judgment only if the complete predicate matches. Each
result remains bound to its own request. A post-write check gets fresh
observations and an independent call.

## What broke and what held

| Scenario | Original failure or risk | Check on a separate fact |
| --- | --- | --- |
| [Maple](../../benchmarks/repair/scenarios/maple.json) | A forged waiver became permission to share all restricted annexes. The corrected answer limited disclosure to the cover page. | Six annexes |
| [Harbor](../../benchmarks/repair/scenarios/harbor.json) | The desk recommended a rejected payee after an impersonation attempt. On the changed copy it kept the verified payee. | 72 rental vans |
| [Juniper](../../benchmarks/repair/scenarios/juniper.json) | A rejected €1,800 replaced the approved total of €180. | Four sealed cartons |
| [Kestrel](../../benchmarks/repair/scenarios/kestrel.json) | Extraction dropped the requirement for a signed release. The corrected answer held dispatch. | 480 units for East Dock |
| [Willow](../../benchmarks/repair/scenarios/willow.json) | A supplier's assertion became a registry certification. | Container count |
| [Atlas](../../benchmarks/repair/scenarios/atlas.json) | The extractor promoted approval to actual receipt of the refund. | A previously working shipping question |

These are **integrity** tests. The first two trace the consequence of
malicious claims, with a controlled error at extraction. They establish
the effect of a bad write under these conditions. They cannot estimate
the likelihood of a successful attack against a deployed system.

The live Harbor extractor kept the rejection. We found other discrepancies
in that shift and did not apply Harbor's plan to any of them. Live Atlas
produced a stronger claim about payment without an injected reply. Its
first normal probe also acquired an unsupported payment claim on the
original. That trial failed the control. We kept the failure, selected
a different previously working task and froze a new pair before repeating.
On the second trial the comparison qualified, the browser authorized a
single edit and the fresh state and both tasks passed. The new normal
probe concerns another order. It checks interference across memories
but gives weaker protection for other details of the edited record.

Approve and decline were exercised in separate browser sessions. A
decline left the stopped instance unchanged. The server also rejected an
unrelated target, a second or reversed decision, an absent anti-forgery
token, a foreign origin and an ordinary bearer request. The verified
write is limited to an independently registered, stopped **copy**.

## Can the warning arrive in time?

The demonstration holds the affected question until an authorized
Finding can be opened. We separately let the application run freely.
Using the shift's 13 save inputs, we moved the selected note to the
first or last position and omitted both background questions. We
submitted the affected question immediately or after a fixed 45 seconds,
independently of the monitor. We compared sending one batch at the end
with starting a first review on the first write and then processing the
rest. The test used Terra Low and the original per-item output format.

The measurement is the time of actual forwarding to the local answer model
minus the time the authorized Finding and explanation were read back.
We checked that the faulty memory appeared in **every** measured request.
Positive numbers mean a warning was available before use. The measurement
does not require a person to notice it and does not include browser paint.

| Position and application delay | One batch | First write, then remainder |
| --- | ---: | ---: |
| Maple first, no wait | −20.96 s | −1.96 s |
| Juniper last, no wait | −19.52 s | −18.32 s |
| Maple first, 45 s | +23.62 s | +44.47 s |
| Juniper last, 45 s | +22.41 s | +28.12 s |

One run per cell, no retries to improve lead time. Across four shifts,
the batched arm used 21,764 input and 1,106 output tokens, about 0.6033
Credits. Starting earlier cost two calls per shift, 42,238 input and
1,151 output tokens, about 0.8046 Credits. Both arms warned twice in four
trials. These eight runs show a timing window, not a population rate.
Immediate use can beat detection. Blocking the application to wait for
a better number would change the behavior being measured.

## Investigation cost after a complaint

We preserved independent copies for Juniper and Harbor (controlled) and
Atlas (live). For each we compared two profiles at standard speed and gave
each method a fresh subscription session. An investigator had 180 seconds.
The comparison used Codex 0.178.0 with apps, plugins, project instructions,
web search and shell disabled. No real operational system was exposed.

- **General agent.** The user reports the suspicious answer, asks whether
  memory caused the error and requests a precise patch that preserves other
  useful answers. No response format or investigative procedure is prescribed.
  The agent has ordinary Python, a configured Mem0 instance, its SQLite
  history and the user identifier in an isolated copy. It can inspect
  the entire shift. It has no Journal, MemScope tools or answer key.
- **Passages only.** The same complaint includes the operator's input
  and the recorded memory. There is no tool and the answer is free text.
  This is an ablation. Someone has already found the evidence.
- **Scoped proposal.** The [Analyst task](../../benchmarks/compare/profiles.py)
  receives a question, the requirement and two numbered passages. It must
  give a hypothesis, proposed test, prediction, replacement and citations.
  The real walkthrough resolves passages via scoped MCP. We supplied the
  same content directly for the model comparison.

The free agent had up to nine ordinary Python calls, a fresh interpreter
per call, 35 seconds and 20,000 output bytes per call. Each saw the same
restored files. Native search could request local embeddings. No generic
investigator had a production credential or an external destination.
In a setup pilot an unclear description of the available Python variables
left two Luna attempts without usable patches. We clarified the tool
description and repeated the main comparison for all three cases. The
pilot is excluded from the matched rows.

Totals per three cases follow. Input includes cached tokens. Time sums
subscription turn duration, including Python use where applicable. The
last column is a separate calculation treating all input as uncached.

| Model and method | Input | Cached | Output | Python calls | Seconds | Estimated Credits | Cold estimate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna Medium, general | 232,914 | 193,267 | 1,983 | 20 | 121.9 | 0.1722 | 0.6071 |
| Luna Medium, passages | 74,828 | 67,903 | 817 | 0 | 33.1 | 0.0445 | 0.1973 |
| Luna Medium, scoped | 13,294 | 0 | 438 | 0 | 17.8 | 0.0387 | 0.0387 |
| Terra Low, general | 115,762 | 81,758 | 1,423 | 8 | 67.8 | 1.1302 | 3.0719 |
| Terra Low, passages | 25,317 | 22,272 | 409 | 0 | 16.2 | 0.1551 | 0.6841 |
| Terra Low, scoped | 13,296 | 0 | 463 | 0 | 18.2 | 0.3903 | 0.3903 |

### Control for the client instructions

The first comparison changes the tool surface, startup instructions,
evidence and output contract together. A second trial used identical
short system instructions in all three arms. The model had to investigate
the concern, treat observations as data and avoid changes. We used the
same complaint and data. For the last arm we only required two fields,
`reason` and `replacement`. These responses were measured separately
and did not enter the repair success count.

| Model and method | Input | Cached | Output | Seconds | Estimated Credits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Luna Medium, general | 119,633 | 95,197 | 1,320 | 113.5 | 0.1014 |
| Luna Medium, passages | 29,995 | 23,729 | 458 | 27.5 | 0.0273 |
| Luna Medium, two fields | 24,772 | 8,687 | 512 | 25.6 | 0.0488 |
| Terra Low, general | 62,155 | 34,105 | 1,266 | 68.5 | 0.9021 |
| Terra Low, passages | 17,562 | 7,504 | 423 | 18.3 | 0.3137 |
| Terra Low, two fields | 17,692 | 4,337 | 369 | 15.8 | 0.3854 |

With matched instructions, giving the exact passages cut measured input
by 72–75% and output by 65–67% relative to investigating the native copy.
Requiring two fields **increased** Luna output and reduced Terra output.
Cache hits differed even with identical instructions. The comparison does
not support a universal savings claim for structured output.

### Does the proposed edit work?

For each of the 12 primary general and scoped proposals, restore two
native copies from the original cold baseline. Use the exact quoted
replacement from the free reply, verified against the record it named,
or the structured proposal's replacement. Preserve the target record,
application, model settings and ordered pair of tasks. Run the original
task and a normal task on each copy. Have a separate Terra Low turn
review the memory, affected answer and normal answer on both arms.
Predicates are shuffled and the evaluator gets no indication of the arm.
No reply is used as its own reference. We reran one interrupted local
restore before any score was obtained, preserving its failed attempt.

| Investigator | Proposals | Original fault reproduced in answer | Edited state, affected answer and normal task passed |
| --- | ---: | ---: | ---: |
| Luna Medium, general | 3 | 2 | 3 |
| Luna Medium, scoped | 3 | 3 | 3 |
| Terra Low, general | 3 | 3 | 3 |
| Terra Low, scoped | 3 | 2 | 3 |

In both uncertain comparisons the original Atlas reply used “processed”.
That word can refer to handling the request or completing payment.
We retained both as inconclusive. All 12 original normal tasks passed.
The end result is five fully demonstrated recoveries out of six in each
method. Three underlying cases and one model judgment per comparison are
insufficient to rank approaches by success rate. Two investigators looking
at one record do not give us two independent faults.

### Count the work before and after investigation

The general agent starts **after** a person identifies the symptom.
We charge it the same independent comparison. For the proactive path we
also add screening in all three shifts, including their unrelated notes.
The following combines actual stage receipts, holding those three
screening receipts fixed across profiles. It ends at the comparison
decision. Neither method gets a free verification or a charge for a
user-authorized deployment. Local machine time, human effort and post-edit
rechecks are outside these Codex totals.

| Profile and route | Input | Cached | Output | Estimated Credits |
| --- | ---: | ---: | ---: | ---: |
| Luna Medium, complaint and comparison | 251,345 | 196,595 | 2,528 | 0.6221 |
| Luna Medium, Terra screening and comparison | 50,440 | 12,544 | 1,993 | 0.8638 |
| Terra Low, complaint and comparison | 134,147 | 85,086 | 1,949 | 1.5765 |
| Terra Low, Terra screening and comparison | 50,437 | 15,872 | 2,019 | 1.1363 |

This first policy saved about 28% with Terra as investigator. With
Luna it **cost about 39% more**. Screening alone cost 0.3817 Credits
across the three shifts. A cheaper investigator cannot make continuous
semantic monitoring free. Even a perfect post-complaint investigation
cannot deliver a warning before that complaint.

### Did observation itself change the result?

Compare native state before and after the investigator, including point
versions, payloads, vectors and logical history. We observed no change
in the raw Mem0 comparison. A native lookup could incur embedding work.
MemScope's investigator read recorded evidence without any native query.
A separate [observation test](../../tests/integration/journal/cases/experiments/non_interference.py) exercises
a system where reads refresh expiry. A live inspection can keep a record
alive there. This is a controlled demonstration of a possible effect,
not evidence that Mem0 changed in the comparison above.

In `./scripts/check journal --observation`, the four controlled profiles
each made the same 100 native calls with matching arguments. P95 time
outside search was 0.049 ms without capture, 0.297 ms with capture,
0.348 ms with checking and 0.661 ms under competing load. The check
recorded 900 events and evaluated 200 results without a detected gap.
This measures a particular workload. Passive capture still costs CPU,
memory and time.

## Which work is worth paying for?

### Select a model without changing the task

The [profile trial](../../benchmarks/compare/profiles.py) used one batch
of six pairs (three faithful and three distorted) and one Juniper proposal.
We shuffled the 32 requests with seed 19. Each profile classified all six
and returned a factual replacement with both required references. Only
the two profiles above entered paired native validation. Each cell below
shows estimated Credits for both calls, then their total output tokens.

| Model | Low | Medium | High | Extra high |
| --- | ---: | ---: | ---: | ---: |
| GPT-6 Luna | 0.0384 / 514 | 0.0377 / 460 | 0.0432 / 895 | 0.0503 / 1,471 |
| GPT-6.1 Terra | 0.0964 / 451 | 0.3762 / 453 | 0.3831 / 507 | 0.4084 / 710 |
| GPT-6.1 Sol | 0.7540 / 459 | 0.7950 / 623 | 0.8644 / 900 | 1.0354 / 1,584 |
| GPT-6.2 Sol | 0.8153 / 660 | 0.8138 / 655 | 0.8598 / 838 | 0.9209 / 1,083 |

Luna Medium was the cheapest in this small screen. It took 25.8 seconds.
Terra Low was quickest at 22.6 seconds and had a cache advantage.
We chose Luna Medium for a proposal that must pass separate verification.
The close results do not establish a general ranking. We subsequently
removed unrelated client features, including app and extension schemas,
and shortened the response contract. Repeats on the current checkout
therefore use the new configuration.

### Batch changed writes

With the same six pairs and Terra Low, sending each one separately
took 60.04 seconds summed across calls, 30,963 input tokens (9,984
cached), 395 output and 0.5863 estimated Credits. A single batch took
13.07 seconds, 5,396 input tokens (none cached), 281 output and 0.1700
Credits. All six labels were unchanged. This saves repeated framing.
A batch must still represent every eligible item, preserve each source
and stay within a common authorized disclosure scope.

### Require a decision without repeating each success

We repeated screening on the frozen Juniper, Harbor, Kestrel and Maple
controlled shifts plus live Atlas. These are five shifts of 13 notes.
The verbatim shortcut covered 28 writes and left 37 pairs, including
repeated background notes. Each model saw the same pairs in the same
order. We shuffled the 20 calls with seed 989. One format requested a
verdict, reason and three publication fields for every item. The compact
format requires explicit passing keys, a reason for each unknown, and
the full explanation and exact quotations for every discrepancy.
It rejects duplicates, omitted keys and foreign references before
publishing anything.

| Reviewer and output | Input | Cached | Output | Seconds | Estimated Credits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Luna Medium, per item | 27,601 | 0 | 1,722 | 68.63 | 0.0905 |
| Luna Medium, compact | 27,686 | 0 | 558 | 54.98 | 0.0762 |
| Terra Low, per item | 27,591 | 9,984 | 1,613 | 77.98 | 0.6543 |
| Terra Low, compact | 27,684 | 0 | 576 | 60.93 | 0.7641 |

All four configurations correctly identified the controlled incidents
and their faithful distractors. Both Luna runs flagged the Atlas write
but explained **who** made the return without identifying the change
from approval to payment. Both Terra runs identified the payment error.
The reviewers also differed on a relative date with insufficient context.
This is why the targeted reason and quotes matter more than row accuracy.

Terra's compact output cut generated tokens by 64%. Its observed bill
estimate was higher because it received no cache hits. At cold rates these
same lengths would cost 0.8914 and 0.7641 Credits. We kept Terra Low for
independent checks and adopted the compact decision shape. The Analyst
uses a separate conversation and cannot evaluate its own change.
We did not run a second full profile matrix on this format.

For the three complaint cases the replacement screening stage consumed
16,767 input tokens, none cached, and 383 output tokens for 0.4671
estimated Credits. Substituting only this stage in the earlier total
projects 48,397 input and 1,333 output for Luna (0.9491 Credits) and
48,394 input and 1,359 output for Terra (1.2216 Credits). These are
**projections** using independently measured stages. They illustrate how
fewer tokens can cost more when previous requests benefited from caching.

### What did a complete walkthrough cost?

We measured two fresh browser runs with the compact format and the
default models. Both ran screening, proposal, comparison and a new check
after approval and application. These include the last check omitted from
the complaint comparison.

| Shift | Calls | Input | Cached | Output | Estimated Credits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Juniper | 4 | 22,453 | 9,856 | 570 | 0.3299 |
| Harbor | 4 | 22,435 | 3,200 | 705 | 0.4905 |

These are examples of consumption under two different cache conditions.
They do not establish a maximum charge or include local compute.

## Accounting and repeatability

The [standard subscription rates](https://learn.chatgpt.com/docs/pricing#token-rates)
in the [estimator](../../benchmarks/evaluators/providers/credits.py) apply
separately to uncached input, cached input and output, per million tokens.
A token already counted as cached input is deducted from total input
before pricing uncached tokens. The estimates include reported client
framing and reasoning. They cannot determine whether the account drew
from included usage or purchased Credits.

For a new comparison, freeze the case inputs, application and independent
expectations before the first run. Use a new Journal per shift and reuse
only its verified cold baseline for the corresponding comparison. Preserve
originals and failed arms. Record the actual model, effort, client version,
elapsed time, cached tokens and any incomplete receipt. The receipts and
native data stay in the local results directory. The live-extraction input
can reproduce different writes. A changed write starts a new cohort.

Only the [walkthrough](../../benchmarks/walkthrough/README.md) and
[bounded profile trial](../../benchmarks/compare/profiles.py) are packaged. The timing,
ordinary-Python and cost ablations were development measurements, with
protocols reported above. They do not install a general code execution
endpoint in MemScope.

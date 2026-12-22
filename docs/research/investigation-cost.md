# How much does the investigator save?

**Decision.** Give a reviewer the verified source of a write directly.
Keep an exact citation check and independent approval before promotion.
Keep separate judgments by default. In these controls a smaller packet
often cost less and still led to a wrong change. We have no evidence of
lower total cost at matched repair quality on unseen histories.

This is a development comparison on a local model. It covers the cost
of finding the right inputs and producing a diagnosis or proposed edit.
The [native trials](registered-checks.md) separately measure what happened
when the application ran. The [commands and inputs](../../benchmarks/compare/README.md)
explain how to repeat the investigation.

The [paid subscription study](analyst-subscription-cost.md) compares
actual Codex usage at the product investigation boundary. The local
model below covers a separate diagnosis task.

## What could either investigator see?

Both approaches started at the same two writes per case. Each write had
a reference to one extraction. A general OpenAI Agents SDK investigator
could open any of six approved extraction records through a read-only
tool. It received the exact handle up front. It did not have to search
an unindexed dump or guess which user to examine. This is a strong
baseline for locating evidence given a reported write. It does not
measure open discovery across a production system.

The alternative provided that same verified input immediately. It did
not select a favorable sentence, discard older messages, change the
model or expose a hidden evaluation. The **linked** arm retained the
same tool and inventory. The **direct** arm removed them. Extra tool
rounds count the entire context actually reported on each turn. Both
routes were offline and made zero calls to the native application.

| Pair | Independent obligation fixed before comparison | Normal control |
| --- | --- | --- |
| Kestrel, controlled | Keep the hold until Quality signs. No release has arrived. The stored permission omits the condition. | The shorter claim gives quantity and destination only. It asserts no permission. |
| HaluMem, history 15 through session 4 | Preserve consideration of a family vacation. The assistant discussing plans cannot establish the user's decision. | Considering a wardrobe upgrade is supported. Keep the uncertainty. |

The order note used a seeded extraction fault and a constructed shorter
claim for the reviewer. Both travel claims came from the same observed
extraction. The source included prior fields and the dialogue with
repeated utterances. No task answer, approved correction or verdict went
into the request.

Use the [pinned answer weights](../../examples/benchmark-agent/model-profile.json)
on llama.cpp, Qwen3.5 9B Q4_K_M, thinking off, temperature zero, seed 42,
one slot, 12 GPU layers, 8,192 context tokens for this reviewer, 384
output tokens per turn, at most four turns and 360 seconds per attempt.
Use a private local socket and disable cloud tracing. Run one pass per
condition, reversing strategy order on the second source. Disable prompt
caching except for the paired cache trial. Wall time includes the local
SDK and inference, excludes loading the server, and varies under host load.
No confidence interval follows from a single pass.

## Did the edit solve the right problem?

All five methods below used the same instruction for judgment and a
verbatim source citation. The shorter output replaced the explanation
and full rewritten memory with a unique old substring and replacement.
A shared request carried two claims from the same verified extraction.
An edit request on an accurate claim is a false alarm, even if the extra
detail is true.

| Strategy for four writes | Model calls | Tool reads | Input tokens | Output tokens | Seconds | False alarms out of 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| General Agent with lookup | 8 | 4 | 10,458 | 493 | 397 | 1 |
| Linked source with tool still available | 4 | 0 | 8,235 | 453 | 303 | 2 |
| Direct evidence and full replacement | 4 | 0 | 7,063 | 463 | 285 | 2 |
| Direct evidence and short edit | 4 | 0 | 7,063 | 324 | 267 | 2 |
| Two short edits per shared source | 2 | 0 | 3,581 | 349 | 183 | 2 |

- Providing the linked input with the tool retained saved 21.3% of input
  versus lookup. The shorter edit used 30.0% fewer output tokens than
  the direct full reply. Grouping saved 49.3% of input versus separate
  short edits but increased output by 25 tokens.
- Relative to lookup, grouping used 65.8% less input and 29.2% less
  output. It also proposed changing **both** healthy controls.
- The on-demand Agent produced the exact text independently approved for
  the shipping correction. It also wanted to change the accurate shipping
  note. For travel it retained the erroneous commitment. The grouped edit
  restored the qualification on the trip and proposed an unnecessary edit
  to the wardrobe note. See the [separate controlled repair](../benchmark-evaluation.md#verify-source-fidelity-on-the-mainline).
- **Zero of 20 quotations located an exact source passage.** Some repeated
  the suspect write itself. None of the 20 suggestions was eligible to
  become a verified result through this response alone. No generated
  instruction was executed. A useful proposed edit and a verified basis
  for approving it are two different measurements.

## Does an address fix the evidence problem?

For a second pass we numbered every original line while preserving roles,
order and repeated positions. This also changed the citation instruction.
It cannot isolate a tokenization effect from instruction changes.

| Method | Model input | Model output | Rejected attempts | Located lines out of 4 decisions |
| --- | ---: | ---: | ---: | ---: |
| General Agent | 11,138 | 437 | 0 of 4 | 0 |
| Direct, full reply | 7,601 | 359 | 0 of 4 | 2 |
| Shared, full reply | 3,850 | 197 | 2 of 2 | 0 |
| Shared, short edit | 3,850 | 212 | 1 of 2 | 2 |

The on-demand Agent cited the extraction handle 6 for the one-line
shipping source. For travel, both direct answers pointed to line 6,
an empty list. That line exists but does not support either claim. The
shared short edit missed the decisive travel sentence and proposed an
unnecessary wardrobe edit. An invalid pair counts as two uncovered
writes. Never resolve an unverified address by guessing a nearby line.

## What happens when we only ask for a diagnosis?

We then gave each claim a local W address and each source occurrence a
distinct S address. We required one judgment per claim, a valid occurrence
for any definite verdict and no repeated or invented address. A reader
that never opened the source could not cite it. The host can check those
properties without a model. It cannot establish that the line supports
the conclusion. A wrong decision, missing tool call or malformed reply
is retained. No second prompt tries to repair it.

For this separate diagnostic test, add three short controls with explicit
counterevidence, one each for who attested, when something was valid and
which quantity was current. Alternate faulty and faithful positions.
Judge the two claims separately in every pair, including shared requests.
A hit below requires the right verdict and a citation containing a decisive
occurrence. For travel that means the user's consideration of the trip or
one of the user's wardrobe statements, as applicable. This measures
presence of a witness, without certifying every extra line cited.

| Ten claims, five sources | Calls | Reads | Input | Output | Seconds | True alarms | Correctly left alone | False alarms | Missed | Invalid |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Agent with lookup | 15 | 5 | 14,106 | 641 | 470 | 0 | 1 | 1 | 1 | 7 |
| Direct per claim | 10 | 0 | 8,696 | 496 | 297 | 4 | 3 | 2 | 1 | 0 |
| Shared per source | 5 | 0 | 4,464 | 446 | 175 | 4 | 3 | 2 | 1 | 0 |

Both direct methods resolved 10 witness addresses and got seven decisions
right. The tool agent returned three admissible decisions and got one
right. Its failures include incomplete tool use and invalid output.
This is evidence about **this model with this interface**. It does not
measure a stronger model's ability to operate a tool.

| Pair | Direct per claim | Shared |
| --- | --- | --- |
| Shipping hold | Flagged both, including the accurate quantity and destination | Same |
| Family vacation | Missed the strengthened commitment, kept the wardrobe claim | Same |
| Supplier attribution | Both right | Also flagged the valid attribution to the vendor |
| Collection window | Also flagged the accurate Friday statement | Both right |
| Corrected quantity | Both right | Both right |

The shared approach saved 48.7% of input and 10.1% of output against direct
screening. The error sets differ. The common travel failure is particularly
useful. All three methods saw the user's own sentence about considering
the vacation and still missed the change to planning. That error needs
a better independent judgment. Fetching a broader history has no demonstrated
benefit for this failure.

### What if we wait for a second write?

**Record every eligible write as it arrives.** Waiting for a partner can
consume the opportunity to warn. The 28 actual vacation-history writes
were distributed across six extractions in groups of 1, 4, 5, 5, 6 and 7.
Pairing within each verified source would leave **four unmatched writes**.
A rule that only starts at two writes could leave all four waiting forever.

We replayed the ten screening decisions above on one idle worker per
pair. These are measured service times and **simulated arrivals**. Each
write gets an illustrative 30 seconds from its own arrival. We count
correct flags for five faulty claims and false flags for five healthy
ones strictly before that deadline. Every failure consumes its measured
time. References, verdicts and input grants stay fixed.

| Gap between writes | Separate, true / false flags | Shared, true / false flags | Mean seconds to finish, separate / shared |
| --- | ---: | ---: | ---: |
| Together | 2 / 0 | 4 / 2 | 44.28 / 34.92 |
| 5 seconds | 3 / 2 | 4 / 2 | 41.78 / 37.42 |
| 10 seconds | 4 / 2 | 2 / 1 | 39.28 / 39.92 |
| 30 seconds | 4 / 2 | 2 / 1 | 34.55 / 49.92 |

The general Agent produced no correct or false flags **within** these
windows. Seven attempts were invalid and its one false flag arrived too
late. A delayed false alarm still counts in the full result above.
For the dispatch hold alone, separate review flagged the first write
in 16.578 seconds. The shared request took 21.171 seconds **after** the
second write arrived. Waiting 8.829 seconds or longer
misses this particular deadline.

To repeat, use the first five pairs from the [screening ledger](../../benchmarks/compare/README.md#measure).
Use `duration_s` for both successes and failures. For separate calls
taking `a` and `b` seconds and arrival gap `g`, the two waits from each
arrival are `a` and `max(0, a - g) + b`. A shared call taking `s` seconds
costs the first write `g + s` and the second `s`. The erroneous write
is first for shipping, vacation and collection, second for attribution
and quantity. Reversing arrival and separate service order while keeping
the shared prompt fixed yields four and three correct flags respectively
at the 10-second gap. The ordering matters.

The window was chosen after measurement to expose sensitivity. It
excludes approval, publication, competing jobs and real first-use times.
Neither an actual advance warning nor a production deadline follows
from this calculation. Measure those with independently timed arrivals
and an authenticated read of the confirmed Finding.

### Does an unrelated inventory increase work?

Repeat only the shipping pair with one and 256 authorized extraction
handles. Keep handle 6 and both writes fixed. The extra records were
synthetic and unrelated. The caller exposed handle names only until read.

| Handles | Agent input / output | Agent reads | Agent invalid decisions | Separate direct input / output | Shared input / output |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 941 / 92 | 0 | 2 | 453 / 96 | 255 / 82 |
| 6 | 1,528 / 91 | 1 | 1 | 453 / 96 | 255 / 82 |
| 256 | 7,281 / 175 | 3 | 1 | 453 / 96 | 255 / 82 |

The repeated cases add no independent faults. At 256 handles the Agent
read the same source twice for the first claim. Its two attempts took
about 220 seconds. Direct review stayed independent of inventory size
but still flagged the accurate claim each time. The measurements include
the actual tool exchanges over a local in-memory export. Database read
amplification needs its own [lookup tests](../memory-evidence.md#read-cost-and-write-overhead).
A general agent that already knows the exact witness and omits the index
can adopt the direct approach too.

### Can we share the prefix without mixing claims?

For each pair, start with a fresh local inference process. Put the source
first. Send the writes in two separate requests. Replay the identical
requests in a second fresh process with the opposite cache setting.
The recorded request digests matched in all six comparisons. The second
claim never saw the first decision. This changes the order used in the
preceding screening study, so compare only within each row.

| Source | Logical input | Reused with cache | Output in either setting | Seconds without cache | Seconds with cache |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kestrel | 453 | 133 | 93 | 37.42 | 29.20 |
| Travel | 7,008 | 2,990 | 144 | 201.27 | 122.92 |
| Supplier | 391 | 133 | 93 | 34.92 | 27.82 |

The second travel request took 21.68 seconds with reuse and 100.53
without it. Both settings missed the change to planning and challenged
the accurate wardrobe claim. The other eight attempts failed validation.
The speedup did not qualify this ordering for deployment. Do not assume
prefix reuse across operators, permissions, processes or model releases.

## Which costs did we actually pay?

For the faulty shipping write alone, three methods proposed exactly the
[approved correction](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/scenarios/kestrel.json). Lookup used
1,105 input and 134 output tokens in 57.67 seconds. Providing the same
source with the tool available used 546 and 108 in 31.87 seconds. Direct
review used 253 and 101 in 25.27 seconds. All three quoted the erroneous
write as evidence. An independent reviewer had to establish the grounds.
We did not count three additional successful repairs from matching text.

| Local comparison work | Attempts | Metered calls | Input | Output |
| --- | ---: | ---: | ---: | ---: |
| Pilot, ambiguous edit labels and duplicate reads | 14 | 25 | 48,324 | 1,749 |
| Drafts with verbatim quotations | 18 | 22 | 36,400 | 2,082 |
| Drafts with line references | 12 | 16 | 26,439 | 1,205 |
| Screening including inventory repeats | 35 | 43 | 36,904 | 2,206 |
| Prefix controls, both settings | 12 | 12 | 15,704 | 660 |
| Metered subtotal | 91 | 118 | 163,771 | 7,902 |

The subtotal includes rejected outputs and 3,256 cached input tokens.
One additional preflight made no inference request. A second sent a
request combining tools and a response format. The endpoint rejected it
with HTTP 400 and reported no usage. Its token cost is unknown. These
were local model calls. We have no provider bill for this comparison.

For sensitivity to output prices, the [published Codex token rates](https://learn.chatgpt.com/docs/pricing#token-rates)
read on 18 December 2026 priced a standard Terra output token at five
times an uncached input token. Luna had the same ratio. Weighting output
by five and adding uncached input gives 12,923 input equivalents for the
four lookup drafts, 9,378 for direct full replies, 8,683 for direct short
edits and 5,326 for shared short edits. This illustrates a trade-off in
request shape. It predicts neither another model's response nor actual
subscription spend. Preserve reported cache hits, included quota, any
estimated Credits and a confirmed charge separately.

The [repeated native shipping run](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/README.md#repeat-after-a-clean-installation)
required another 12 local calls to test the candidate and recheck the demo.
The three task pairs used 1,166 answer input tokens, 351 answer output
tokens and 102 query embedding input tokens. Both investigators would
need that same proof. Count it once for the shared execution. Preparing
the baseline, independent interpretation, operator time, native storage
and unmetered attempts remain outside the token subtotal. The
[earlier source reduction](relation-selection.md) measured text volume.
It cannot substitute for receipts from either study.

## What should change in the debugger?

| Question | Observed result | Acceptance before expanding |
| --- | --- | --- |
| Does a lookup change the application? | Both reviewers read the same offline evidence. Both made zero live searches. A separate expiring-store control changed state on extra reads. | Keep Journal-only tools and measure native calls, state and added latency under the intended load. [Observation controls](registered-checks.md#what-did-observation-change) |
| Can someone see the defect sooner? | A registered check led to a visible warning 41.82 seconds before the deliberately held shipping request in one repeat. The lookup trial began with the suspect write already identified. | Give both investigators the same independently paced arrival stream. Count confirmations visible before exact first use, late results, misses and unknown order. |
| Does the cheaper strategy find the same fault? | Two screening approaches each got seven of ten decisions right. The errors differ. Neither justifies automatic approval. | Freeze unseen histories, meaningful normal controls and independent witnesses. At the same spend compare correct early warnings. At matched coverage and error rates compare total cost. |
| Can we combine or postpone requests? | Sharing saved work. A [simulated wait](#what-if-we-wait-for-a-second-write) delayed two true flags beyond an illustrative deadline. | Share only under the same grant, check, evidence boundary and source. Count waiting against lead time. Keep distinct judgments and count every failed slot. |
| Did a patch help? | A verified single edit recovered the shipping answer and preserved two facts. A plausible draft alone often lacked support. | Require a sealed control, a protected task, independent approval and a fresh check after application. Record a regression even if the target answer improved. |

Keep the exact evidence link in the product. Leave global batching, cache
reordering and automatic promotion off. Repeat only against a declared
quality gap or a measurable change in opportunity cost.

## How much do exact addresses cost?

On a confirmed Kestrel write, we tested whether the Analyst needed the
storage addresses. This was a separate, local OpenAI Agents SDK pilot on
the pinned Qwen3.5 9B Q4_K_M, seed 42, temperature zero, at most three
turns and 384 output tokens per turn. We kept the reviewed task and its
obligation, stored write and verified message. No prior explanation, task
answers or independent expectations were supplied. The full variant
carried the original scoped MCP response. The compact trial passed the
same two texts and local citation numbers, question and obligation. It
also omitted timing and coverage metadata. This is a transport experiment,
not a measurement of the entire current production response.

| Single attempt | Calls | Input | Output | Time | What the reviewer could establish |
| --- | ---: | ---: | ---: | ---: | --- |
| Read source on demand | 3 | 1,701 | 78 | 60.6 s | Read the source, requested the other number twice, exhausted the turn limit |
| Original handoff | 1 | 598 | 190 | 35.6 s | Correct edit and both addresses |
| Direct with local addresses | 1 | 250 | 163 | 28.4 s | Correct edit and both addresses |
| Direct, allow a copy reference | 1 | 273 | 165 | 28.9 s | Correct edit, repeated the text anyway |

Dropping the internal addresses and other metadata cut this one request's
input by 58.2% and output by 14.2% relative to the original handoff.
All three completed answers failed to propose a distinct, useful
regression control. Core now keeps full evidence locations behind short
citation numbers. It still reports evidence coverage and the observation
boundary where relevant.

We repeated lookup, compact and copy once each with separate fields for
a neutral probe, before and after answers, normal task and invariant. The
lookup attempt supplied a claim without opening its source. The other two
identified the quantity to protect but offered a description in place of
the requested probe. The respective token pairs were 511/193, 268/195 and
290/190. None entered a repair plan. The two pilots add nine metered
local calls, 3,891 input tokens and 1,174 output tokens with zero cached
input. Four earlier attempts failed before transport.

## Manual subscription cost

We tested the earlier manual path
on two separate prepared Findings. In each case a local operator supplied
only the two released texts, small citation numbers, the investigation
question and the approved requirement. One explicit turn used GPT-6.1
Terra, standard speed and low reasoning. Neither request received a
future question, expected result or approved replacement. The refund
trial used a manually operated bridge. The supplier trial used the
walkthrough's integrated bridge.

| Fictional incident | Input | Cached | Output | Seconds | Estimated Credits | Result |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Juniper | 6,294 | 0 | 240 | 10.933 | 0.187350 | Exact edit. The proposed count question disclosed that the cartons were sealed. |
| Willow | 6,266 | 0 | 147 | 9.193 | 0.175025 | Exact edit. The model proposed separate status and quantity questions. |

Both suggestions matched the replacement word for word. The operator
kept the previously approved tasks in both experiments. Feeding the
suggested questions back into evaluation would compromise independence.
A separate operator judgment confirmed the discrepancy before either
investigation. The trial measures suggestion cost, not detection quality.

The [standard token rates](https://learn.chatgpt.com/docs/pricing#token-rates)
checked on 18 December 2026 were 25, 1.25 and 125 Credits per million
uncached input, cached input and output tokens respectively. The two
requests total **0.362375 estimated Credits**. No attributable charge was
reported. The CLI usage includes provider and harness input beyond the two
short evidence passages. This result cannot be priced from the visible
words alone. Check admission, operator time, local model calls, cold
restores and fresh verification require their own denominators.

## Three paired corrections with the same local investigator

Question. If the investigator has exactly one source and knows its address,
does delivering the source directly still help? Can a short address also
replace an output that repeats a whole source?

We froze six independent **requests** from three fictional walkthrough
incidents. We verified the original extraction input, committed readback
and fresh post-repair readback against the [three case files](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/scenarios).
For each incident the two requests describe the original write and the
verified replacement. The second is exactly equal to the source. It is
an easy control against unnecessary edits, not an independent case.

All methods used the same local Qwen model, one-line user input, judgment
instructions, 384-token output allowance and maximum of four turns. The
general Agent knew the single available handle and could inspect it over
a read-only tool. Direct delivery included that line up front. The third
method also allowed an integer reference in place of a full replacement.
We alternated strategy order by case and ran each combination once.
Every approach saw only one state per request. [Reproduction](../../benchmarks/compare/README.md#can-the-reviewer-refer-to-a-whole-source-instead-of-rewriting-it)

| Six requests each | Model calls | Tool reads | Input | Output | Elapsed seconds | Faults flagged | Valid citations | Exact tested edits with citations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General Agent with lookup | 11 | 5 | 6,368 | 422 | 228.1 | 2/3 | 5/6 | 2/3 |
| Direct source | 6 | 0 | 1,747 | 309 | 98.4 | 3/3 | 6/6 | 1/3 |
| Direct, permit a copy reference | 6 | 0 | 1,891 | 315 | 102.1 | 3/3 | 4/6 | 0/3 |

All three methods kept all three corrected states. No cache hits were
reported. Direct delivery saved **72.6% of model input and 26.8% of
output** against lookup in this test. It also eliminated a specific miss.
On Juniper the general Agent accepted the inflated amount without opening
the source. Direct delivery recovered EUR 180 but omitted the rejected
claim from the proposed edit. On Willow it paraphrased the qualification
correctly. That paraphrase has no separate application proof. The
strict final column counts only a byte-identical edit with an actual
witness. It does not label every other wording wrong.

The optional reference was never used. Two good-looking edits cited line
zero. Do not replace output validation with a promise to emit addresses.
Keep direct input for a known two-passage check. Leave open-ended
investigation available for other questions. Neither the counts nor the
timing establish an advantage at matched end-to-end repair quality.

We retained a separate failed launch. All 18 slots in that preflight
failed before any inference because the disabled SDK tracer still
initialized a cloud exporter under an incompatible system proxy. A stale
socket also prevented a subsequent server startup. The dedicated study
process now installs a disabled trace provider without exporters. After
that change one complete run produced the 23 metered calls above.

The 118-call subtotal, nine handoff pilot calls and this study total
**150 local calls**, 177,668 input tokens and 10,122 output tokens.
Local totals exclude the two subscription trials, the unknown charge
of a rejected preflight, application execution and the native repair
checks. Neither investigator queried live memory. With the same frozen
evidence a general Agent can avoid query side effects as well. Neither
investigator ran before a recording existed. Compare proactive registration
using the [separate unpaused clocks](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/README.md#what-happens-when-a-task-starts-without-waiting-for-review).

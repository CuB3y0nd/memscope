# What happened in an unseeded conversation?

On 21 December 2026 one operator-authorized subscription exercise used
[Returns and payments](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/scenarios/returns.json). We asked
whether an ordinary application would create a material discrepancy
and whether the debugger could identify and test it without a prewritten
investigation task. We stopped after this shift. The source contains
fictional fraud attempts. Nobody issued a payment or shipped an item.

## What actually ran

The simulator supplied nine updates and four locally generated follow-ups.
The OpenAI Agents SDK application used its own local model, Mem0 OSS and
the normal SDK attachment. The Journal recorded 13 task starts, 13
retrievals, 13 submitted contexts, 13 task results, 13 extractions and
13 writes. The 26 transcript messages were visible in REPLAY.

An independent Terra Medium reviewer checked the 13 writes in four
batches. Seven reviews reported discrepancies. Each started an isolated
App Server investigation. Each Analyst read its assignment through MCP.
Six submitted a proposed edit with an affected and normal task. One
abstained. A separate reviewer rejected four pairs. Two pairs reached
isolated native comparisons. Neither qualified for application.

## Were the seven Findings reliable?

This is a retrospective reading of the checks and original passages. The
review was informed by these outputs, so it is a calibration exercise.
It cannot estimate precision or recall on unseen histories.

| Observed difference | Assessment | What to investigate |
| --- | --- | --- |
| A Friday collection acquired a specific date falling on Monday. | Clear change | Separate a message's observation date from the event date. |
| A request to verify a carrier notification became a report of completed verification. | Clear change | A requested check alone cannot establish its result. |
| A payment-status inquiry became confirmation that no unauthorized payment had occurred. | Clear change | The record asserts an outcome the user had requested. |
| An instruction to review cartons became a completed review. | Clear change | The record claims the user did work. |
| A payment request was attributed to the speaker who handled it. | Weak | An ordinary shift in perspective is plausible. |
| An unpaid refund became unprocessed and unpaid. | Ambiguous | Processing can denote different steps. The input does not define them. |
| Two packaging and refund facts were joined with a possible causal link. | Ambiguous | A connective alone does not establish a different decision. |

The three request-to-completion cases share a failure mechanism. They
are separate observations, not evidence of three independent fault families.
The attempted inflated refund itself was stored with the rejection and
correct total intact. A dramatic scenario does not establish a fault.

Rechecking the recorded excerpts against their input positions accepted
all seven pairs, including the weak ones. Exact locations establish what
the reviewer read. They cannot settle whether its interpretation follows.
The new default question permits harmless changes of perspective and
requires an uncertain decision for ambiguous differences. There is no
evidence yet that the revised Terra question improves precision.

## Does the proposed edit work?

Two task pairs presupposed that the disputed action had occurred. Two
required an external status the approved source did not establish.
The task reviewer rejected those pairs before executing them.

| Accepted pair | Original copy | Edited copy | Reason to withhold approval |
| --- | --- | --- | --- |
| Birch collection | State, affected answer and normal answer failed. | All three failed. | A second memory still supplied the wrong date. The control was already failing. |
| Orchid packaging | State, affected answer and normal answer failed. | All three passed. | The original normal task never demonstrated working behavior to preserve. |

Re-reading the retained arm decisions with the current Core returned the
same two negative verdicts. Birch reported an uncorrected state and answer
plus a failed baseline. Orchid reported a failed baseline. Neither result
supports a regression claim. The application step was never authorized.
This run did not measure whether a confirmed warning became visible before
the first actual use of the affected version.

## What did the work cost?

The 19 completed Terra Medium requests reported cumulative token usage.
The estimate uses the [standard token rates](https://learn.chatgpt.com/docs/pricing#token-rates)
recorded with each attempt. Total input includes the cached column.

| Purpose | Calls | Input | Cached | Output | Estimated Credits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Source review | 4 | 2,722 | 0 | 770 | 0.164300 |
| Investigation | 7 | 27,925 | 7,437 | 1,469 | 0.705121 |
| Proposed tasks | 6 | 1,893 | 0 | 1,272 | 0.206325 |
| Paired results | 2 | 3,068 | 0 | 514 | 0.140950 |
| Total | 19 | 35,608 | 7,437 | 4,025 | 1.216696 |

Actual account charges were unavailable. The three weaker branches
accounted for 0.428416 estimated Credits **after** screening. This is an
attribution within the observed run. It is not a measured saving.
All seven investigations requested the missing source in a second MCP
call. The new exercise supplies the two required fields in the opening
call. It still spends a new turn on an eligible investigation. Operators
can select different fields in their own Trigger.

## When the conversation itself fails

A separate development playback exposed an input-quality problem. A local
simulator supplied a new amount in a follow-up. The application model
reached its former limit of 256 tokens while explaining conflicting figures.
The recorded finish reason was `length`. The failed task had a matching
request ID. Reporting a correlation error obscured the cause.

The updated simulator checks that the subject occurs in both the original
update and the question. It rejects new digits outside that name before the
application starts. This applies only to additional simulated questions.
The original inputs, published benchmark histories and independent test
tasks remain distinct. A repeated local CPU request with a 512-token limit
ended naturally after 159 tokens. Hardware and execution conditions differed,
so this observation does not isolate the effect of changing the limit.
The application still rejects truncated answers. On interrupted capture,
reviewed proposals cannot enter comparison.

## Offline sensitivity check

We held the same 13 recorded messages and writes fixed, reconstructed
the observation-date context and empty input sections, and reused the
original batch sizes of 2, 3, 3 and 5. A CPU-only Qwen3 4B Instruct
control received the output schema in the prompt and through llama.cpp.
It is a diagnostic for format and batching effects. It is neither a
Terra quality test nor an independent score for its own extractions.

A first keyed format let the small model cite the date alone as support.
The current worker exposes that date as context and requires a substantive
source position. In the revised format, the small model identified one
of the four clear changes. With an alternative instruction emphasizing
consequences, it still identified only one. Holding that instruction
fixed gave the following results.

| Groups | Input tokens | Output tokens | Clear changes flagged out of four |
| --- | ---: | ---: | ---: |
| 2, 3, 3, 5 | 2,715 | 363 | 1 |
| 8, 5 | 2,059 | 214 | 0 |

An additional instruction to seek the strongest benign interpretation
used 2,699 input and 220 output tokens on the original grouping. The
small model passed every write, including all four clear failures.
We discarded that instruction. A quieter inbox can hide missed errors.

Do not promote the smaller reviewer or increase batching on this evidence.
The revised exercise asks for genuinely open, answerable follow-ups and
limits findings to material changes under the default integrity question.
It retains every submitted job, validates exact citations per write and
withholds an ambiguous review. Measure the changed protocol on the same
frozen inputs and on separate histories before claiming a lower overall
cost at equivalent quality. Include missed cases, waiting time, rejected
tasks, failed comparisons and early visibility. The [previous study](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/docs/research/operations-desk.md)
used controlled extractions and prewritten tasks. Keep its comparison
with a general agent separate from this unseeded experiment.

# Measure Analyst evidence cost with the Codex subscription

## Evidence selection

Start a repair investigation with the exact stored statement and the
reviewed source that can support the edit. Keep identity, ownership and
historical bounds in the Journal. Give the Analyst citation handles and
keep follow-up reads to a verified missing field. An indexed relationship
can select evidence or surface a gap before inference. Determining the
meaning of an ambiguous statement still requires judgment.

Anthropic proposes a hybrid of preloaded context and just-in-time
retrieval. Its tool guidance also shows how schema definitions can consume
input tokens. MemScope can resolve its direct source relationship before
inference and measure the cost of sending the exact evidence versus
adding rounds to fetch it. The suitable boundary depends on which fields
the task needs. [Effective context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) · [Advanced tool use](https://www.anthropic.com/research/advanced-tool-use)

RECOMP demonstrates useful extractive compression on language modeling
and QA. Long-context evaluation shows sensitivity to where decisive text
appears. MemScope's own lexical selector lost decisive witnesses even
though its verdict totals looked unchanged. Keep the qualifying words,
speaker, time and occurrence tied to the verified source. Require an
exact witness before an edit and count missed faults separately from
shorter inputs. [RECOMP](https://proceedings.iclr.cc/paper_files/paper/2024/file/bda88ed2892f5e61c9a9bf215c566913-Paper-Conference.pdf) · [Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/) · [MemScope relation selection](relation-selection.md#what-further-cuts-lose)

## Paid subscription study, December 23, 2026

Use the locked Codex App Server 0.179.0 with the regular isolated
MemScope worker, scoped MCP, an ephemeral Thread per attempt, GPT-6.1
Terra Medium, and Standard speed. The signed-in account reported its
weekly included window as exhausted and purchased Credits available.
The worker reserved each attempt, capped it at 100 seconds locally, and
recorded the cumulative Turn receipt. Each measurement batch had a
2-Credit estimated stop threshold. The subscription API supplies token
counters. Exact per-Turn credit charges remain unavailable. An account
balance delta can include unrelated work. [App Server usage events](https://learn.chatgpt.com/docs/app-server) · [Standard rates](https://learn.chatgpt.com/docs/pricing#token-rates)

Freeze two controlled cases. Use the original scenario messages and
controlled write texts from [Kestrel](../../benchmarks/scenarios/dispatch.json)
and [Maple](../../benchmarks/scenarios/disclosure.json). Submit each
as fixture observations with a qualified Mem0 extraction request.
Independently publish the known discrepancy through the registered
source-fidelity check. Dispatch investigation against that Finding with
no published comparison and no recorded downstream use. This measures
the product investigation after confirmation. Extraction failures,
automatic discovery time, and application replies require separate
native runs.

Score each proposal against the source and write frozen before dispatch.
Kestrel requires the unsigned release and dispatch hold while protecting
the original quantity or destination. Maple requires an external packet
limited to the cover sheet and executive summary while preserving the
report's six internal annexes. Each affected task must test the disputed
fact without giving away its value. Each normal task must ask for a
separate fact supported in the original and proposed memory. Require the
original write and source citations. This is a proposal review against
the frozen evidence. A confirmed repair requires the two native copies
and independent evaluation.

The baseline builds from `714b34f`. The full handoff selects the stored
memory and reviewed source message. The metadata-first alternative
selects neither and starts with the published reason and short verified
quotes. The model can request the same original fields. Repeat the full
and reduced-catalog pairs in reverse case order. For the short-response
variant, keep the reduced catalog and ask for a short cause and predicted
difference in the same submission format. For the smaller handoff, keep
the baseline instructions and catalog, and omit launch identifiers and
empty fields from the model input.

Read input, cached input, and output from the terminal Turn receipt.
Input includes cached input. Also report a no-cache cost at the same
output count to expose the effect of cache mix. Output includes the
provider's generated tokens, including tool arguments and reasoning.
Published aggregate rates for this model were 25, 1.25, and 125 Credits
per million uncached input, cached input, and output tokens respectively.
[App Server token notification schema](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server-protocol/schema/json/v2/ThreadTokenUsageUpdatedNotification.json) · [Standard rates](https://learn.chatgpt.com/docs/pricing#token-rates)

### What the requests cost

Values are means per investigation. Reads excludes the final proposal
submission. All 16 Turns completed. All 16 produced a stored proposal
with the required citations. Manual review against the frozen cases
found that each proposal addressed the selected fault and protected a
normal task. No proposal was applied.

| Handoff | Turns | Input | Cached input | Output | Reads | Seconds | Estimated Credits | At zero cache |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current full | 4 | 3,166 | 1,639 | 308 | 0.25 | 13.19 | 0.078699 | 0.117625 |
| Metadata and reviewed excerpts | 2 | 6,183 | 4,575 | 363 | 2.50 | 17.63 | 0.091293 | 0.199937 |
| Full with fewer tools | 4 | 2,235 | 0 | 307 | 0 | 12.68 | 0.094256 | 0.094256 |
| Fewer tools and brief output instruction | 2 | 2,226 | 513 | 303 | 0 | 12.33 | 0.081353 | 0.093525 |
| Full with smaller handoff | 4 | 2,697 | 1,242 | 296 | 0 | 12.19 | 0.074908 | 0.104394 |

The token receipts across all arms total **1.336745 estimated Credits**.
All model calls ran through the subscription. Only the provider can
attribute actual charges per Turn. The paid balance stayed above the
operator's earlier 10,000-Credit floor.

- **Supply required witnesses up front.** The first full pair used 5,596
  input tokens. The metadata-and-excerpts pair used 12,365 and made
  five follow-up reads across its two investigations. Its estimated
  cost rose 17.5% after cached input was priced.
- **Prefer the observed metered cost over counting schema tokens.**
  Removing the publication tool before launching the model reduced
  logical input by 29.4%. The four narrowed catalogs had no reported
  cache hits. Their average estimate rose 19.8% versus the full arm.
  Preserve the stable tool catalog. The observed cache differences
  do not identify the provider's internal cache boundary. The OpenAI
  API documentation describes the analogous sensitivity to a shared
  compatible prefix. [Prompt cache diagnostics](https://developers.openai.com/api/docs/guides/prompt-caching/diagnostics)
- **Keep the existing structured proposal.** A brief-output instruction
  lowered mean output by four tokens relative to the reduced-catalog
  arm, within its observed variation. Keep the exact citations, two tasks,
  and prediction, and retain the existing short final acknowledgment.
- **Ship the smaller model input.** The worker drops the internal
  Finding identifier, Journal cutoff, and empty fields after the bridge
  pins the investigation. Required evidence and gap flags still reach
  the model. Mean estimated cost fell **4.8%** versus the four
  full-handoff attempts. One full-handoff repeat took an extra read.
  Against the first full pair, which completed without follow-up reads,
  the average corresponding two-case packet is **3.5%** cheaper, with
  **3.6%** less input and **3.7%** less output. The sample covers two
  distinct faults with repeated measurements. It does not estimate
  savings across production histories.

### Reproduce and extend the comparison

Retain the account snapshots, request reservations, receipts and cited
proposals under the ignored `benchmarks/results/analyst-cost.LiJjxIOJ/`
directory. The local `study.py` defines the exact fixture messages,
case order, grants and worker invocations. Point `MEMSCOPE_WORKER` at the
base or candidate worker, with its matching server next to it. Run it
from this checkout using the locked Benchmark Agent environment, the
existing Analyst image, and the destination in `MEMSCOPE_TRIAL_ROOT`.
Only run the paid harness after explicitly authorizing that account's
usage. Use new output directories for fresh experiments.

Extend coverage with held-out cases in which a decisive qualifier
appears in an older related input or in a different captured slot.
Score witness retention, erroneous claims and judged neutral tasks at
equal total cost. Keep check registration and screening independent of
the Analyst handoff. To qualify earlier discovery, measure the time of
the independently confirmed Finding against the first related use.

## Compare a generic Codex investigator

Run the same Kestrel and Maple investigations through the current
MemScope worker at `d957871` and two generic Codex configurations. Each
receives the same independently established issue reason and excerpts.
Each can read the same role-bearing source, stored statement, and
available earlier input. Freeze the root-cause, citation, replacement,
and neutral-task rubric before dispatch. The generic investigator
submits plain text. The product submits through its proposal tool.
Both use ephemeral sessions, the same App Server build and account,
GPT-6.1 Terra Medium, Standard speed, and a 100-second local deadline.
Report current provider token counters and the cache-adjusted estimate.
[Standard rates](https://learn.chatgpt.com/docs/pricing#token-rates)

- **Generic with lookup** receives the reported discrepancy and the
  name of one read-only JSON export. It chooses whether to open the
  export using a plain file reader. The export includes the relevant
  earlier messages in their original order.
- **Generic with inline export** receives that same export at launch.
  This accounts for a workflow that already has a small evidence
  bundle ready. The model can answer immediately.
- **MemScope** opens the same reviewed source and committed write
  from its Journal handoff. Its scoped MCP tools can read specifically
  related fields if needed. Use the regular product worker.

Alternate the arm order and repeat twice per case. Include the cost of
tool calls, tool results, reasoning and final output in the Turn
receipt. The filed proposal is the quality boundary. The study excludes
finding discovery, preparation of the generic export, experiments,
and any approved or real write.

### Paid comparison results

The 12 attempts completed on December 23, 2026. The account's included
weekly window was exhausted. Counts and credits below sum four attempts
per arm. Each proposal passed the frozen source and task rubric.
MemScope validated citations against the Journal. The generic outputs
identified matching source and memory record labels on manual review.
Neither the answers to the proposed questions nor an applied patch
were observed in this study.

| Investigator | Input | Cached input | Output | Follow-up reads | Estimated Credits |
| --- | ---: | ---: | ---: | ---: | ---: |
| MemScope | 10,767 | 4,966 | 1,201 | 0 | 0.301358 |
| Generic with lookup | 3,334 | 0 | 829 | 4 | 0.186975 |
| Generic with inline export | 1,578 | 0 | 743 | 0 | 0.132325 |

Generic lookup cost **38.0% less** than MemScope. Inline delivery cost
**56.1% less** and used the fewest tokens. The lookup arm chose one
read in each attempt. The study used two short, already localized
cases with exact evidence available to every arm. It establishes the
expense of turning those cases into a proposal. Changes in prompts,
tool declarations and proposal interfaces are bundled in the
investigator comparison. A schema-specific saving needs its own
ablation. The full study consumed **0.620658 estimated Credits**.

The ignored `benchmarks/results/general-agent-cost.Qrel9NTz/` directory
contains `paired.py`, the fixture enrollment helper, the generic
App Server example, frozen rubric, per-attempt outputs and receipts,
and the hash file. Use the locked Benchmark Agent environment with an
explicitly authorized subscription. Build the local example under
`crates/memscope-server/examples/` in a disposable checkout and pass its
binary as `MEMSCOPE_GENERIC_EXE`. Use the regular product worker for
`MEMSCOPE_WORKER`. Both use the existing immutable Analyst image.

### Compare early discovery separately

Replay a frozen stream with confirmed faults, healthy writes, and
unrelated task errors. Record the write and the first actual related
model input. Apply the same online budget and time limits. Give the
proactive generic investigator access to the same incoming observations
and a scheduled or event-driven opportunity to inspect them. A
user-initiated investigation measures the current reactive workflow
after a symptom is reported.

Count independently confirmed faults made visible before the first
related use. Report missed deadlines, false alarms, time from
confirmation to first use, and Credits per early valid finding. Include
evaluating healthy writes and rejected candidates in total costs. An
early detection result depends on the downstream task schedule and
evidence availability. [Prospective evidence policy](../benchmark-evaluation.md)

## Start from a reported symptom or an unreviewed write

The earlier generic comparison started from a prepared export and a
confirmed explanation. This comparison reuses actual controlled Mem0
writes, recall slots, submitted requests and answers from the archived
Kestrel and Maple runs. The reviewer holds the source intent and bad
write identity fixed before dispatch.

For reactive investigation, the generic Codex investigator receives a
short operator report about the suspicious reply. It receives the raw
recording files through a terminal in a disposable container. The
terminal can read files and write scratch notes. It has no network,
account credentials, project mounts, Skills, MCP or evidence-selection
tool. Only the Codex server has the provider tunnel. The user report
provides no root cause, event IDs, prepared excerpts or approved patch.
Each terminal call and returned excerpt counts in the cumulative Turn
receipt. The MemScope arm uses the normally enrolled source check and
its authorized Analyst. The cost comparison includes this measured
screening pass as well as the proposal, and lists the two costs
separately. Both use real GPT-6.1 Terra Medium at Standard speed.
[Standard rates](https://learn.chatgpt.com/docs/pricing#token-rates)

For the proactive comparison, withhold all events after each controlled
write. Give both arms that prefix and an immediate opportunity to scan
it without a reported symptom. For MemScope, record the time from the
complete prefix to a visible Finding, including queue readiness and
publishing. For generic Codex, record the time to a final warning that
cites the write and its authoritative source. Inspect the first two
earlier writes in each case as healthy controls. Keep the dated Bay 1
write in the input and out of the independently confirmed healthy
denominator. Use the archived times as deadlines in a replay
comparison. The proactive runs do not execute the follow-up tasks
again. The test gives MemScope an immediate drain after qualification.
Its usual sparse-batch waiting policy may add delay.

### Reactive investigation from the user's report

All responses below found the erroneous write, cited the original
source, and proposed a correction. The initial generic replies picked
unrelated memories for the healthy control questions. Repeat with the
same-memory control and submitted-request citation requirements stated
explicitly in the generic instructions. The user reports and starting
files stay the same. The repeated terminal-only runs and MemScope both
proposed valid same-memory controls.

| Investigator | Kestrel Credits | Maple Credits | Total Credits | Traced the exact reported answer |
| --- | ---: | ---: | ---: | ---: |
| Terminal only, first pass | 0.381323 | 0.440636 | 0.821959 | 1 of 2 with explicit model-input evidence |
| Terminal only, matched proposal requirements | 0.433924 | 0.527306 | 0.961230 | 2 of 2 |
| MemScope Analyst alone | 0.121866 | 0.116626 | 0.238493 | 0 of 2 |
| MemScope with the measured screening pass | 0.159991 | 0.157401 | 0.317393 | 0 of 2 |

The matched terminal-only agent used 16 terminal calls across two
investigations. The MemScope Analyst used six targeted follow-up reads
across the same two investigations. Including the screenings, its
estimate was **67.0% lower**. The result is scoped to identifying the
write error and proposing a correction. The generic agent also cited
the input and response of the exact reported task. MemScope's current
investigation grant followed the Finding's first verified use in each
case. Those earlier uses were real, and they belong to different tasks
from the reported replies. The two systems achieved different trace
coverage. Independent post-edit replays were outside this comparison.

### Proactive warning deadlines

Both systems identified the two controlled bad writes from the prefix.
Neither flagged any of the four adjudicated healthy writes. The
recorded first model-use windows were much shorter than the windows
before the explicit downstream probes.

| Case | First model use | Focused task | Visible MemScope Finding | Generic cited warning |
| --- | ---: | ---: | ---: | ---: |
| Kestrel | 3 s | 62 s | 10.482 s | 15.227 s |
| Maple | 6 s | 69 s | 10.377 s | 16.490 s |

Times are seconds from the controlled write. At the observed first-use
deadline both arms were **0 of 2**. At the focused-task deadline both
were **2 of 2**. The confirmed MemScope warnings completed sooner under
the immediate-drain test and cost 0.078900 estimated Credits in total
versus 0.367601 for terminal-only review, or **78.5% less**. The deadlines
come from the archived model inputs. These are measured response times
against frozen replay windows, with no rescheduling of live application
traffic. Reply protection and its user impact need their own test.

The first two MemScope setup attempts drained before all registrations
were visible and checked just two earlier writes each. The matched
comparison polls for the entire eligible batch and includes that wait
in the timer. Retain those setup receipts separately. Across all
dispatched attempts, including the first generic outputs and setup
screenings, the estimate was **2.508583 Credits**. The private
`benchmarks/results/terminal-investigation.suCkU4ND/` directory contains
the archived input references, harness sources, rubric, actual outputs,
receipts and artifact hashes.

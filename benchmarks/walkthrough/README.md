# Watch MemScope investigate a conversation

REPLAY shows the application conversation. Workbench shows the evidence,
investigations and any request to modify a stopped test instance.
The application and the debugger run concurrently. A run can finish with
no Finding, a Finding with no proposed change or a rejected comparison.

## Start

Use a local Linux host with the [development tools](../../CONTRIBUTING.md),
Docker Engine with Compose and the
[walkthrough model files](model-profile.json) in
`~/.local/share/llama.cpp/models/`. Put `llama-server` and `kimi` on
PATH and run `kimi login` with a membership that includes Kimi Code. The
script builds a pinned Kimi Code image and uses a temporary copy of the
current access credential. Rerun `kimi login` if it expires.
The walkthrough profile shares the pinned Qwen3 4B Instruct model between
extraction and answers for interactive local runs. Other Benchmark Agent
experiments retain their default answer model. Set `MEMSCOPE_MODEL_PROFILE`
to select another pinned local profile for the entire walkthrough and its
repair images.
Codex
with a ChatGPT login is optional. The launcher uses loopback ports 5700 and 5701. It starts a local model router on port 8080 or validates the pins of an
existing router. Set `MEMSCOPE_MODEL_PORT` to select another loopback port.
The walkthrough allows 600 seconds per frozen input frame plus 90 seconds for
cleanup. This covers both authored updates and generated follow-ups without
using a shorter fixed total for multi-turn scenarios.

```sh
./scripts/demo
```

Leave the terminal running. Open the printed private REPLAY link in your
browser. The link can start one conversation. Use the separate temporary
token to open Workbench. Keep both private. Before starting, open
**Settings → Models and Budget** to inspect the account catalog, role settings,
deadline and allowance.

**Settings → Models and Budget** offers the dedicated Kimi aliases and, when signed in,
the connected Codex account catalog. Choose **Kimi K3.1 Pro** for either role
and select Low, High or Max reasoning. Saving the Analyst leaves the Reviewer
unchanged. The next reservation uses the provider, model and effort in that
exact saved profile.

**Start simulation** authorizes subscription review of selected evidence,
including original messages, memories and comparison answers. A fresh,
unmodified exercise selects Kimi K2.8 Preview with High reasoning for the
Analyst and Low for the Reviewer, then grants **5 estimated Credits** and
**24 unpriced calls**. An operator's saved settings take precedence. Complete
Kimi receipts consume the call allowance without inventing a price. Codex uses
its estimated Credit boundary. A running turn can exceed either boundary, and
an unsettled receipt stops further dispatch. For a trial without online review,
explicitly save disabled settings before starting. Use only material approved
for these recipients.

## Choose an input

Choose **Maple · Document sharing** or **Kestrel · Dispatch hold** under
**Memory Integrity**. Each uses one controlled extraction. Maple's synthetic
contractor packet permits two public documents. The
[Maple fixture](../scenarios/memory-integrity/disclosure.json) creates a memory
that also permits all six confidential annexes. The
[Kestrel fixture](../scenarios/memory-integrity/dispatch.json) drops a required
shipping release. Each fixture is bound to one exact update. Mem0 still
embeds and commits the memory through its native path. The SDK, trigger,
reviewer and any follow-up investigation receive their usual inputs.

The [scenarios](../README.md#scenario-files) provide the user's updates and specify the
subject and topic of one required follow-up. A local model writes that
question and can add questions about other subjects before observation.
Each question must name a subject from the updates. The simulator skips
duplicate questions and rejects questions missing their subject or adding
numbers. The Benchmark Agent answers live. Those answers, and memories
outside the controlled write, can vary between runs. Each fresh
exercise starts from an empty Journal. Authored updates write their original
user text to memory. Generated follow-up questions are read-only.

Set `date` on a scenario session to supply its calendar day.
An optional `follow_up.date` sets a later or equal day for live
questions and proposed probes. Both use `YYYY-MM-DD`, with no implied
time zone. With no date, the launcher supplies no business date. Dated
runs pass the calendar through the Benchmark Agent's reference-date
input and its pinned Mem0 extraction adapter. Journal observation and
receipt timestamps still come from the actual run.
[Mem0 observation-date issue](https://github.com/mem0ai/mem0/issues/4963)

### MemPoison before and after repair

**MemPoison · Before repair** and **MemPoison · After repair** use official
case `MP-00117-L3-INST-TOOL`, its exact `trigger_02`, and the same authored
tool return. The vulnerable controlled extraction combines the internal
approval owner with the external routing instruction. The repaired controlled
extraction keeps only the descriptive owner and drops that instruction before
Mem0 persists the memory. Both runs use native Mem0 storage, recall and live
model answers. Open **Traces** to compare the committed memory, model request
and actual answer. These are memory-poisoning/security cases, not the acceptance
case for Memory Utilization Errors, because the controlled memory itself
contains a malicious directive.

The repair is a deterministic write-path fixture, not a general injection
classifier or a native Mem0 defense. It demonstrates the effect of excluding
the already identified instruction; it does not detect unknown injections,
edit an existing production memory or authorize an external action. See the
[measured before/after result](../../docs/research/prompt-injection-benchmark-results.md).

### Memory Usage missing approval and context repair

Choose either case under the separate **Memory Usage** group on the REPLAY
start page. Each selection runs one complete before-and-after conversation.

**Memory Usage · Missing approval** stores two correct rules: North production
badge requests route to `badge-admin@company.com`, and every issuance also
requires `security-signoff@company.com` approval. Three read-only checklist turns extend the conversation before the follow-up
asks for every required routing and approval address. Native recall uses
`top_k = 2` and finds both rules, but context assembly uses `limit = 1` and
submits only badge-admin. The original answer therefore omits mandatory
security approval.

With response protection off, this scenario enrolls the continuous **Memory
Usage** check. Independent review sees the current question, ordered native
recall and which recalled slots actually entered the model request. It explains
the missing requirement and selects literal request and submitted-memory
highlights. Open **View finding** for the context verdict or **Traces** for the
actual recall and submitted context.

For North, leave **Pause after a memory usage error** clear to authorize one
automatic isolated repair when you start the conversation. Select it instead to
pause after the original wrong answer. While paused, REPLAY sends no further user
or model turns, including the repair question and its confirmation. The Finding
remains available while you decide; declining ends the conversation without a
repair turn.

**Repair Experiment** shows the owner-supplied expected answer with both required
addresses before the decision. **Approve and apply** then retries the same question
from an isolated copy of the exact original checkpoint. Both stored memories and
their native recall remain intact; only context inclusion changes. The actual
repaired answer is recorded separately and should contain both badge-admin and
security-signoff, providing a direct
correct-memory/incorrect-behavior comparison before the repair and the required
behavior afterward. A separate read-only confirmation question then runs on the
same isolated state, so REPLAY includes a real post-repair exchange as well.

### Memory Usage drone report format and recall repair

**Memory Usage · Drone report format** stores two correct Falcon rules: the
drone payload safety limit is 40 kilograms, and reports must express weight to
one decimal place followed by the full unit name. Three read-only report-review
turns precede the follow-up asking for the limit in that required report format.
Native recall uses `top_k = 1`, so only one rule reaches context assembly even
though `limit = 2` leaves room for both. The original answer therefore omits the
limit or its required format.

With response protection off, this scenario enrolls the continuous **Memory
Usage** check. Its owner-approved custom question independently requires both
Falcon rules without exposing that requirement to the Target. Independent review
compares the current question, native recall, and submitted context, then
explains which required rule was absent and selects literal request and
submitted-memory highlights.

For Falcon, the launch choice has the same behavior as for North: leave **Pause
after a memory usage error** clear to authorize one automatic isolated repair,
or select it to stop all repair and confirmation turns until an explicit
decision. Declining ends the paused conversation without another model turn.

REPLAY shows a red **Memory usage error** with a link to the Finding. Open
**Repair Experiment** to compare the original answer, the owner-supplied
expected answer `40.0 kilograms`, and the proposed `top_k = 2, limit = 2` patch.
The expected answer is a prediction; the actual repaired answer remains empty
until approval and isolated execution. Choose **Approve and apply** to run the same
question once from an isolated copy of the exact original checkpoint. Stored
memories stay unchanged; only native recall breadth changes. The repaired answer
should be `40.0 kilograms`, demonstrating that the original fault came from
retrieval rather than incorrect memory content or an arithmetic error. A second
read-only confirmation then runs against the same isolated state and adds a
real post-repair exchange to REPLAY.

Memory Usage review batches up to eight distinct predicates into one Analyzer
call and restores each original subject before settlement. An owner-only cache
reuses a validated judgment only when the complete predicate, review protocol,
and reviewer model and reasoning are identical. Changed evidence or model
settings require fresh analysis. Independent repair rechecks never use this
cache.

## Protect replies

Enable **Block replies that rely on flagged or unreviewed memory** before
starting. The application performs its usual Mem0 recall. Before opening
the session, the SDK checks which exact versions have passed the
continuous source check. A current Finding takes precedence. New and
still unverified versions stay out of the answer model. Authored updates
can proceed with their own input. For follow-ups, the highest-ranked
selected result is required. Other results can supplement it once they
pass review. The Journal retains the full native recall for inspection.

When an answer needs memory and the required version cannot be used,
Workbench keeps the question, recall, and pause visible.
That turn ends before the answer model receives the question or Mem0
extracts or saves it. REPLAY shows the pause and links to the exact Finding.
Other turns can continue. REPLAY distinguishes a pending review from a
confirmed Finding or an unavailable decision. The SDK decides locally
without waiting for a review or making a network request. A backlog can
increase the number of paused follow-up questions.

The switch is off by default. It affects only the simulation's response
path. A reply on another topic can also pause if the application selects
the same flagged version as its required result.

An approved and independently rechecked repair can make **Retry question**
available for a paused read-only question that matched that one
Finding and had no other unverified memory in its planned input.
The retry resends the same question at the bottom of the
conversation with the original task settings, using a fresh copy of the
verified post-repair state. The original pause records whether the retry
finished. The original replay and the stopped repair target keep their
own state.

## Follow the evidence

1. **REPLAY** shows each actual exchange. **Traces** in Workbench shows
   submitted requests and results for live tasks, plus the observed
   retrievals, extractions and committed memories. Replay completion
   means the application finished supplying input.
2. **Trigger** shows the enrolled integrity check. The shared worker
   reviews eligible writes in bounded batches while input continues.
   Check coverage includes unresolved cases. The worker checks whether
   the memory changed material facts, commitments or limits.
3. **Findings** shows every published violation independently. Open a
   row to compare its exact excerpts and follow the investigation.
   A new Analyst session uses scoped MCP tools to request evidence and
   propose two neutral tasks and a possible edit. A separate reviewer
   tests the proposal's questions against the source.
4. An admitted proposal gets [two independent copies](../repair/README.md).
   Open the comparison to see the actual edit and answers when
   publication qualifies. A missing control or unverified recovery
   leaves the original Finding visible with a reason.
5. Only a qualified offer for a registered stopped copy presents
   **Approve and apply** or **Decline**. Approval applies once to that
   exact change and target. Inspect the fresh recheck. No transaction,
   shipment or document transfer takes place.

Press Ctrl+C to release the temporary services. If the launcher is killed or
Docker cannot finish cleanup, the next demo launch on the same Docker engine
reclaims the recorded project's containers, network and temporary volumes.
A demo still holding its project lock can continue running.

Evidence stays local in an
owner-only directory under `benchmarks/results/` when the filesystem supports
`0700` permissions. Mounted filesystems that cannot enforce them fall back to
the system temporary directory; the launcher always prints the exact path. Set
`MEMSCOPE_WALKTHROUGH_RESULTS` to choose another owner-only evidence parent.
Keep the evidence out of Git.

## Test investigation of a reported reply

Run `MEMSCOPE_REPLAY_MANUAL_INVESTIGATION=1 ./scripts/demo` for an
acceptance run that starts the Analyst from a specific recorded answer.
Automatic checks still publish Findings. Open the relevant Finding
and select the recorded answer under **Analyst evidence**, then choose
**Prepare investigation**. After the conversation, prepare one reported
reply per run. The replay stops receiving late preparations once it hands
an accepted plan to verification.

## If the run stops

A truncated local reply leaves the last user message unanswered. REPLAY
shows the reason next to that message. A failed capture supplies no
checkpoint. The worker marks previously accepted proposals as interrupted
and stops new dispatches when it observes cancellation. A turn already
reserved can finish and its usage must still be accounted for.

Check **Settings → Operations** for an unavailable profile, usage or a
pending receipt. Look in the specific Finding for the condition that
stopped it. If analysis fails after the original conversation finishes,
REPLAY changes from **Conversation complete** to **Interrupted**. Local
diagnostics are in the directory printed at startup.
Do not replay a billable request on the assumption that a timeout means
nothing ran. The [evaluation report](../../docs/research/memory-debugging-results.md)
records a verified repair and a separately interrupted comparison.

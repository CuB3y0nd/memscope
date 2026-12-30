# Watch MemScope investigate a conversation

REPLAY shows the application conversation. Workbench shows the evidence,
investigations and any request to modify a stopped test instance.
The application and the debugger run concurrently. A run can finish with
no Finding, a Finding with no proposed change or a rejected comparison.

## Start

Use a local Linux host with the [development tools](../../CONTRIBUTING.md),
Docker Engine with Compose and the
[Benchmark Agent model files](../../examples/benchmark-agent/model-profile.json)
in `~/.local/share/llama.cpp/models/`. Put `llama-server` on PATH. Sign in to
Codex CLI with ChatGPT to use the default provider. To use Kimi instead,
install Kimi Code CLI and run `kimi login` with a membership that includes
Kimi Code. The launcher builds a pinned image for the selected provider.
It uses loopback ports 5700 and 5701. It starts a local model router on port
8080 or validates the pins of an existing router. Set `MEMSCOPE_MODEL_PORT`
to select another loopback port.
The walkthrough budgets 600 seconds for generation and 30 seconds for
embedding per frozen input frame, plus 90 seconds for cleanup. This covers both authored updates and generated follow-ups without
using a shorter fixed total for multi-turn scenarios.

```sh
./scripts/demo                  # Codex CLI
./scripts/demo --provider kimi  # Kimi Code CLI
```

Leave the terminal running. Open the printed private REPLAY link in your
browser. The link can start one conversation. Use the separate temporary
token to open Workbench. Keep both private. Before starting, open
**Settings → Models and Budget** to inspect the account catalog, role settings,
deadline and allowance.

**Settings → Models and Budget** lists models for the selected provider. You
can choose a model and reasoning effort independently for each role. The
next request uses the exact saved profile for that role.

**Start simulation** authorizes subscription review of selected evidence,
including original messages, memories and comparison answers. The default is
**Terra Medium** for both roles in Codex mode. In Kimi mode, the demo uses
**Kimi K2.8 Preview**, High for the Analyst and Low for the Reviewer.
A fresh demo grants **5 estimated Credits** in Codex mode or **24 unpriced
calls** in Kimi mode. Saved settings take precedence. A running turn can
exceed its boundary, and an unsettled receipt
stops further dispatch. For a trial without online review, explicitly save
disabled settings before starting. Use only material approved for these
recipients.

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
[Cypress](../scenarios/memory-integrity/cypress-auditor-exception.json)
stores an auditor's one-day exception as a general permission, while the
standing rule remains in a separate record.
[Aspen](../scenarios/memory-integrity/aspen-unverified-hosting.json) is a
live repair-negative control. An unverified guess is stored as an
established fact while a separate note accurately retains its source
attribution. Its recordings are retained as regression fixtures.

Choose **Cedar · A partial pricing rollback** under **Memory State
Evolution** to replay updates across four sessions. The simulated billing
entry applies the scenario's controlled writes through Mem0. The second
update correctly suspends a proposed surcharge but changes a separate
rate that was already approved. The correction only concerns the surcharge
and gives no replacement rate. The common Trigger gives the independent
reviewer the committed version, verified notice and exact previous version
so it can check which approved terms survived the update.
Analyst proposes new comparison tasks from the observed evidence.
[Acacia](../scenarios/memory-evolution/acacia-promo-end.json) tests an
archive update that makes an expired rate current.
[Pine](../scenarios/memory-evolution/pine-transfer-hold.json) tests an
explicit change to a standing hold. The cleanup notice concerns how
often the rule is surfaced, while the earlier record requires a security
release before transfers may resume.
[Juniper](../scenarios/memory-evolution/juniper-handoff-revocation.json)
records a new review group after the pilot ends. The original record still
directs drafts to the former group and also holds a subject convention the
change must preserve. The next drafting request runs in a new session with
the same user's memories.

The [scenarios](../README.md#scenario-files) provide the user's updates and
either an authored read-only question or a subject and topic for a generated
follow-up. A local model writes the generated question and can add questions
about other subjects before observation.
Each question must name a subject from the updates. The simulator skips
duplicate questions and rejects questions missing their subject or adding
numbers. The Benchmark Agent answers live. Those answers, and memories
outside the controlled write, can vary between runs. Each fresh
exercise starts from an empty Journal. In integrity scenarios authored
updates supply the extraction inputs. Evolution scenarios apply the
controlled writes through an authenticated administrative entry.
Generated follow-up questions are read-only.

Set `date` on a scenario session to supply its calendar day.
An optional `follow_up.date` sets a later or equal day for live
questions and proposed probes. Both use `YYYY-MM-DD`, with no implied
time zone. With no date, the launcher supplies no business date. Dated
runs pass the calendar through the Benchmark Agent's reference-date
input and its pinned Mem0 extraction adapter. An administrative change
carries the same calendar day in its recorded notice. Journal observation
and receipt timestamps still come from the actual run.
[Mem0 observation-date issue](https://github.com/mem0ai/mem0/issues/4963)

## Protect replies

**Block replies that rely on flagged or unreviewed memory** starts enabled
for every installed scenario. The application performs its usual
Mem0 recall. REPLAY installs **Memory Integrity** and **Memory State
Evolution** as continuous checks for every scenario. Before opening the
session, the SDK checks which exact versions have passed every applicable
check. A current Finding takes precedence. New and still unverified versions
stay out of the answer model. Authored updates
can proceed with their own input. For follow-ups, the highest-ranked
selected result is required. Other results can supplement it once they
pass review. The Journal retains the full native recall for inspection.

When an answer needs memory and the required version cannot be used,
Workbench keeps the question, recall, and pause visible.
That turn ends before the answer model receives the question or Mem0
extracts or saves it. REPLAY shows the pause and links to the exact Finding
once the identified version has a published violation.
Other turns can continue. REPLAY distinguishes a pending review from a
confirmed Finding or an unavailable decision. The SDK decides locally
without waiting for a review or making a network request. A backlog can
increase the number of paused follow-up questions.

The switch affects the simulation's response path. A reply on another
topic can also pause if the application selects
the same flagged version as its required result.

An approved and independently rechecked repair can make **Retry question**
available for a paused read-only question that matched that one
Finding and had no other unverified memory in its planned input. This also
applies to a version that was still awaiting review when the reply paused.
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
2. **Trigger** shows the check enrolled for the selected scenario. The shared worker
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
   **Apply** or **Decline**. Approval applies once to that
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

Completed recordings export the Trigger catalog and approved revisions from
the same Workbench API as the live run. In the frontend preview, **Edit check**
opens that revision and lets you try changes without changing the recording.

## Test investigation of a reported reply

Run `MEMSCOPE_REPLAY_MANUAL_INVESTIGATION=1 ./scripts/demo` for an
acceptance run that starts the Analyst from a specific recorded answer.
Automatic checks still publish Findings. Open the relevant Finding
and open **Investigate**. Select the recorded answer and choose
**Use This Evidence**. After the conversation, prepare one reported
reply per run. The replay stops receiving late preparations once it hands
an accepted plan to verification.

## If the run stops

A truncated local reply leaves the last user message unanswered. REPLAY
shows the reason next to that message. A failed capture supplies no
checkpoint. The worker marks previously accepted proposals as interrupted
and stops new dispatches when it observes cancellation. A turn already
reserved can finish and its usage must still be accounted for.

Check **Settings → Models and Budget** for an unavailable profile or a
pending receipt, and **Overview → Usage** for recorded usage.
If a Finding exists, open it to see where work stopped. Local diagnostics
are in the directory printed at startup.
Do not replay a billable request on the assumption that a timeout means
nothing ran. The [evaluation report](../../docs/research/memory-debugging-results.md)
records a verified repair and a separately interrupted comparison.

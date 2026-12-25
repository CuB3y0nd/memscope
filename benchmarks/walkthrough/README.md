# Watch MemScope investigate a conversation

REPLAY shows the application conversation. Workbench shows the evidence,
investigations and any request to modify a stopped test instance.
The application and the debugger run concurrently. A run can finish with
no Finding, a Finding with no proposed change or a rejected comparison.

## Start

Use a local Linux host with the [development tools](../../CONTRIBUTING.md),
Docker Engine with Compose and the
[Benchmark Agent model files](../../examples/benchmark-agent/model-profile.json)
in `~/.local/share/llama.cpp/models/`. Put `llama-server` and `kimi` on
PATH and run `kimi login` with a membership that includes Kimi Code. Codex
with a ChatGPT login is optional. The launcher uses loopback ports 5700 and
5701. It starts a local model router on port 8080 or validates the pins of an
existing router. Set `MEMSCOPE_MODEL_PORT` to select another loopback port.

```sh
./scripts/demo
```

Leave the terminal running. Open the printed private REPLAY link in your
browser. The link can start one conversation. Use the separate temporary
token to open Workbench. Keep both private. Before starting, open
**Setup → Operations** to inspect the account catalog, role settings,
deadline and allowance.

**Setup → Operations** offers the dedicated Kimi aliases and, when signed in,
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

Choose **Atlas · Refund status** or **Maple · Document sharing** under
**Memory Integrity** to observe live extraction, or **Kestrel · Dispatch
hold** to reproduce a controlled loss of a shipping condition. Kestrel's
handover includes both an unrelated customs hold and a signed release for
another shipment. Its [fixture](../controls/kestrel-extraction.json)
supplies one pinned extraction reply for the exact Kestrel update. Mem0
still embeds and commits that memory through its native path. The SDK,
trigger, reviewer and any follow-up investigation use their usual inputs
and receive no answer key.

The [scenarios](../scenarios/) provide the user's updates and specify the
subject and topic of one required follow-up. A local model writes that
question and can add questions about other subjects before observation.
Each question must name a subject from the updates. The simulator skips
duplicate questions and rejects questions missing their subject or adding
numbers. The Benchmark Agent answers live. Those answers, and memories
outside the controlled Kestrel write, can vary between runs. Each fresh
exercise starts from an empty Journal. Authored updates write their original
user text to memory. Generated follow-up questions are read-only.

## Protect replies

Enable **Use only memories that passed review** before starting. The
application performs its usual Mem0 recall. Before opening the session,
the SDK checks which exact versions have passed the continuous source
check. A current Finding takes precedence. New and still unverified
versions stay out of the answer model. Authored updates can proceed with
their own input. For follow-ups, the highest-ranked selected result is
required. Other results can supplement it once they pass review.
The Journal retains the full native recall for inspection.

When an answer needs memory and the required version cannot be used,
Workbench keeps the question, recall, and pause visible.
That turn ends before the answer model receives the question or Mem0
extracts or saves it. REPLAY shows the pause and links to the exact Finding.
Other turns can continue. REPLAY distinguishes a pending review from a
confirmed Finding or an unavailable decision. The SDK decides locally
without waiting for a review or making a network request.

The switch is off by default. It affects only the simulation's response
path and leaves Mem0 records and historical Findings intact. It can also
pause a reply on a different topic when the application's context builder
would have included the same flagged version.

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

Press Ctrl+C to release the temporary services. Evidence stays local in an
owner-only directory under `benchmarks/results/` when the filesystem supports
`0700` permissions. Mounted filesystems that cannot enforce them fall back to
the system temporary directory; the launcher always prints the exact path. Set
`MEMSCOPE_WALKTHROUGH_RESULTS` to choose another owner-only evidence parent.
Keep the evidence out of Git.

## If the run stops

A truncated local reply leaves the last user message unanswered. REPLAY
shows the reason next to that message. A failed capture supplies no
checkpoint. The worker marks previously accepted proposals as interrupted
and stops new dispatches when it observes cancellation. A turn already
reserved can finish and its usage must still be accounted for.

Check **Setup → Operations** for an unavailable profile, usage or a
pending receipt. Look in the specific Finding for the condition that
stopped it. Local diagnostics are in the directory printed at startup.
Do not replay a billable request on the assumption that a timeout means
nothing ran. The [measured run](../../docs/research/operations-desk.md)
documents a case in which both comparisons stopped.

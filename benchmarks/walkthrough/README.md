# Watch MemScope investigate a conversation

REPLAY shows the application conversation. Workbench shows the evidence,
investigations and any request to modify a stopped test instance.
The application and the debugger run concurrently. A run can finish with
no Finding, a Finding with no proposed change or a rejected comparison.

## Start

Use a local Linux host with the [development tools](../../CONTRIBUTING.md),
Docker Engine with Compose and the
[Benchmark Agent model files](../../examples/benchmark-agent/model-profile.json)
in `~/.local/share/llama.cpp/models/`. Put `llama-server` and `codex` on
PATH. Sign in to a ChatGPT account with an available model and reasoning
setting. The launcher uses loopback ports 5700 and 5701. It starts a local
model router on port 8080 or validates the pins of an existing router.

```sh
./scripts/demo
```

Keep the terminal open. Use the private REPLAY link it prints. The link
can start one conversation. Use the separate temporary token to open
Workbench. Keep both private. Open **Setup → Operations** before starting
to inspect the account catalog, role settings, deadline and allowance.

**Start replay** authorizes subscription review of selected evidence,
including original messages, memories and comparison answers. It may
consume Credits. A fresh, unmodified exercise enables a stop threshold
of **5 estimated Credits**. An operator's saved settings take precedence.
The worker checks the estimate before the next request. A running turn
can exceed the threshold. An unsettled receipt stops further dispatch.
For a trial without online review, explicitly save disabled settings
before starting. Use only material approved for these recipients.

## Choose an input

- [Fictional shifts](../scenarios/) supply a title, description and user
  updates. They include a forged waiver, a disputed payee and a shipping
  hold. Before any observation, a local model can add follow-up questions.
  Each must mention a subject copied from an update. The simulator omits
  duplicates, missing subjects and digits outside that name. This helps
  catch invented prices and dates. It cannot guarantee that a question's
  premise is true. If none qualify, the original updates still run.
  The Benchmark Agent answers on the actual application path. Mem0 chooses
  what to store. An attempted fraud can be recorded correctly.
- A locally installed [development manifest](../README.md#get-the-pinned-files)
  adds its verified conversation histories to the selector. The existing
  loader supplies historical user and assistant turns. History imports
  show recorded messages and extraction events. After the history, the
  Target answers the benchmark's original question from a sealed
  pre-task checkpoint. Historical assistant messages remain original
  turns. Labels and reference answers stay outside the Target and
  investigation. [Original task qualification](../../docs/runner-isolation.md#replay-a-recorded-benchmark-task)

These inputs carry no prescribed faulty extraction, investigation prompt,
experimental question, replacement or expected outcome. Each fresh
exercise starts from an empty Journal.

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

Press Ctrl+C to release the temporary services. The private directory
under `benchmarks/results/` retains local evidence. Keep it out of Git.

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

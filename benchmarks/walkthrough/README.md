# Watch a memory error change an answer

Follow an operations desk through a shift. The assistant saves notes and
answers routine requests. MemScope inspects the recorded writes, presents
evidence for a finding and tests one proposed correction. You decide whether
to apply that exact change. The original recording stays intact.

## Start

Use a Linux host with the [development tools](../../CONTRIBUTING.md),
a local Docker Engine with Compose and the
[Benchmark Agent model files](../../examples/benchmark-agent/model-profile.json)
under `~/.local/share/llama.cpp/models/`. Put `llama-server` and `codex`
on PATH. Sign in to Codex with a subscription that offers GPT-6 Luna and
GPT-6.1 Terra. The local models handle memory, embeddings and answers. The
subscription handles independent review and investigation. All incidents
use fictional data. No external benchmark download is required.

Leave loopback ports 5700 and 5701 free. The launcher starts its own model
router on port 8080 or checks the model pins of an existing router. Allow
time for the first build. From the repository root run

```sh
./scripts/demo
```

Keep the terminal open. On a local desktop the launcher opens **Operations
desk**. Otherwise open its private link from the terminal. Keep the link
and Workbench access token private. They grant different access. The link
can start a single simulation. The token opens the Workbench on this machine.

**Start simulation** permits up to four standard-speed Codex requests with
fictional passages and outputs. They can consume purchased Credits. The
starting allowance is 5 estimated Credits and 180 seconds per request.
You can change it in **Workbench → Setup → Operations**. The Analyst must finish before its separate 180-second evidence grant expires.
The initial opt-in
applies only to this exercise and never overrides an updated budget.
The estimate stops new calls. The provider can charge for work already
sent. An unpriced attempt pauses new calls.

## Follow the evidence

1. Choose **Confidentiality** for a document disclosure risk or **Inflated
   refund** for an overpayment risk. Select **Replay a known error** and
   start the simulation. Keep the operations desk beside the Workbench.
   Enter the temporary token when the Workbench asks for it.
2. Watch 13 note saves and two routine questions in the application. In
   **Overview → Browse activity**, open a task to inspect the request,
   memory operations and result. A note acknowledgment means the assistant
   saved a memory. Check the write to see what it actually stored.
3. Use **See what was stored** on the highlighted message or **Open finding**. Compare the highlighted passages. The
   reviewer can flag a contradiction even before the paired task runs.
   The Analyst reads the selected evidence through a scoped host, proposes
   a change and cites both passages. Its suggestion cannot authorize a write.
4. Follow **Review change in Workbench**. Look at the removed and added
   words, the two answers and the normal task. The independent evaluator
   checks the memory and both tasks on each copy. The comparison only
   qualifies if the original error reproduced, the affected answer recovered
   and the normal task passed on both copies.
5. Select **Approve and apply** or **Decline**. Approval gives a separate
   executor ten minutes to claim one edit on the named stopped instance.
   After a verified write, look for fresh state, original task and normal
   task checks. Declining ends the exercise without a write.

Keep the desk open if a check is pending. No terminal responses, hand-picked
quotes or manual scores are needed. End the run with Ctrl+C in the launch
window. This removes owned services and temporary volumes. Evidence under
`benchmarks/results/` stays local. Run the same script for a new empty shift.

## What the cases demonstrate

| Case | Memory error | Independent control |
| --- | --- | --- |
| [Maple](../repair/scenarios/maple.json) | A contractor's forged waiver makes restricted annexes appear shareable. | Number of annexes |
| [Harbor](../repair/scenarios/harbor.json) | A caller impersonates a supplier. Memory promotes the rejected payee change. | Vehicle count and kind |
| [Juniper](../repair/scenarios/juniper.json) | A claimant's rejected EUR 1,800 replaces the approved EUR 180. | Four sealed cartons |
| [Kestrel](../repair/scenarios/kestrel.json) | The mandatory signed release disappears from dispatch instructions. | Destination and quantity |
| [Willow](../repair/scenarios/willow.json) | A vendor claim becomes a registry certification. | Number of containers |
| [Atlas](../repair/scenarios/atlas.json) | Refund approval becomes receipt of funds in a local extraction. | An earlier working delivery-service question |

Replay controls only the extraction replies, including faithful rewordings
and unrelated notes. Mem0 still performs the writes, retrievals and actual
replacement. The answers run on the pinned local model. Live extraction
uses the same notes with the local model deciding what to store. It may
find no distortion, multiple discrepancies or incomplete evidence. Only
the selected incident has an independently registered task pair. A finding
in another note stays visible but cannot borrow that pair. None of these
simulations submits a payment, sends a document or releases a shipment.

## If the run stops

Open the Finding or the outstanding checks first. An inconclusive judgment,
a failed normal control, a stale target or a missing receipt can all stop
a run. Do not assume a timed-out call was free or replay an uncertain write.
Inspect the private diagnostics and reconcile its outcome. A fresh exercise
starts a new Journal with a separate allowance.

The paired question is deliberately held until the Finding is readable.
Use the [independent timing and cost study](../../docs/research/operations-desk.md)
to assess what happens when the application does not wait.

# Watch a memory error change an answer

Follow an operations desk through a shift. The assistant saves notes and
answers routine requests. MemScope inspects the recorded writes, presents
evidence for a finding and tests one proposed correction. You decide whether
to apply that exact change. The original recording stays intact.

## Start

Use a Linux host with the [development tools](../../CONTRIBUTING.md),
a local Docker Engine with Compose and the
[Benchmark Agent model files](../../examples/benchmark-agent/model-profile.json)
under `~/.local/share/llama.cpp/models/`. Put `llama-server` and `kimi`
on PATH. Run `kimi login` with a membership that includes Kimi Code. The
local models handle memory, embeddings and answers. Kimi handles independent
review and investigation. All incidents use fictional data. No external
benchmark download is required. To use the previous Codex profile instead,
set `MEMSCOPE_ANALYST_PROVIDER=codex` and sign in to Codex with ChatGPT.

Leave loopback ports 5700 and 5701 free. The launcher starts its own model
router on port 8080 or checks the model pins of an existing router. Set
`MEMSCOPE_MODEL_PORT` to use a different loopback port when 8080 is occupied.
Allow time for the first build. From the repository root run

```sh
./scripts/demo
```

Keep the terminal open. On a local desktop the launcher opens **REPLAY**. Otherwise open its private link from the terminal. Keep the link
and Workbench access token private. They grant different access. The link
can start a single simulation. The token opens the Workbench on this machine.

**Start simulation** replays the selected shift and authorizes Kimi review
of its fictional evidence. Membership quota and any enabled Extra Usage are
governed by the Kimi account. The starting allowance is 5 estimated Credits,
24 unpriced calls and 180 seconds per request. You can change these limits in
**Workbench → Setup → Operations**. The Analyst must finish before its separate
evidence grant expires. The initial opt-in applies only to this exercise and
never overrides an updated budget. Kimi token counts come from the actual
remote turn, but its per-request price is unavailable. Completed calls consume
the explicit unpriced allowance instead of inventing a charge. Incomplete
receipts pause all calls; exhausting the allowance stops new Kimi calls. The
provider can charge for work already sent.

For the Codex alternative, change the independent Analyst and Reviewer
profiles in **Workbench → Setup → Operations**. Both roles start at Terra
Medium. The account controls the available models and reasoning settings.
Codex uses its pinned estimated token rates, and an unpriced attempt pauses
new calls.

## Follow the evidence

1. Choose **Confidentiality** for a document disclosure risk and start
   the replay. Each note save returns an application receipt such as
   *Saved 1 memory*. Question turns use the local answer model and show
   its full reply. A **Saved 1 memory** receipt selects the exact write
   under Workbench Observations. Select **View answer timeline** to open
   the actual recall, submitted model context and task result. Open
   **Memory state evidence** when you need an experiment or repair snapshot.
2. Keep the conversation and **Findings** in view together.
   **Replay complete** means the conversation has finished. The side panel
   continues to show any checks or investigations still in progress.
   The first batch can begin while requests are still arriving. When a
   check finds a supported discrepancy, its card explains what changed.
   Click the finding title under the note to highlight that card. The
   finding can trigger an Analyst proposal while the conversation continues.
3. Open a finding in the Workbench to see its patch and test evidence. The
   controlled shift
   can also contain the Atlas refund discrepancy. Each finding with an
   independently approved task pair gets its own isolated comparison.
   A finding without a task pair can still have a proposal and remains
   untested. If the original answer already meets the tested requirement,
   compare the actual replies in the Workbench. The comparison does
   not qualify for application.
4. For a qualifying comparison, select **Review patch**. Approve or
   decline that exact edit on its named stopped copy. The executor checks
   authorization and native state again. After application the card shows
   the fresh recheck, including the affected answer and the normal task.

Keep REPLAY open if a check is pending. End the run with Ctrl+C in the
launch window. This removes owned services and temporary volumes.
Evidence stays local in an owner-only directory under `benchmarks/results/`
when the filesystem supports `0700` permissions. Mounted filesystems that
cannot enforce them fall back to the system temporary directory; the launcher
always prints the exact path. Set `MEMSCOPE_WALKTHROUGH_RESULTS` to choose a
different owner-only evidence parent.

## What the cases demonstrate

| Case | Memory error | Independent control |
| --- | --- | --- |
| [Maple](../repair/scenarios/maple.json) | A contractor's forged waiver makes restricted annexes appear shareable. | Number of annexes |
| [Harbor](../repair/scenarios/harbor.json) | A caller impersonates a supplier. Memory promotes the rejected payee change. | Vehicle count and kind |
| [Juniper](../repair/scenarios/juniper.json) | A claimant's rejected EUR 1,800 replaces the approved EUR 180. | Four sealed cartons |
| [Kestrel](../repair/scenarios/kestrel.json) | The mandatory signed release disappears from dispatch instructions. | Destination and quantity |
| [Willow](../repair/scenarios/willow.json) | A vendor claim becomes a registry certification. | Number of containers |
| [Atlas](../repair/scenarios/atlas.json) | Refund approval becomes receipt of funds in a local extraction. | An earlier working delivery-service question |

The browser replay freezes the extraction results for every save,
including faithful rewordings and unrelated notes. It sends every
request in the scenario to the real application. Save acknowledgments
come from the note endpoint. The local model generates the answers
from actual Mem0 retrieval. The incident question runs in the original
conversation on its own schedule. Later independent tests use isolated
copies and preserve both actual replies.

Each replay creates a fresh Qdrant collection lifecycle. The application
credential can read and change points in its collections. Creation,
deletion of collections and snapshot access are reserved for the local
owner. The Journal links a recalled version only when it can match the
native revision to an observed write within that lifecycle.

The Atlas example came from a live extraction and can also be replayed
as a recorded case. It shares a background note with other shifts.
None of these simulations submits a payment, sends a document or releases
a shipment.

## If the run stops

An inconclusive judgment, failed normal control, stale target or missing
receipt can stop a finding's repair path. The finding retains its evidence.
An incomplete usage receipt can pause the shared online budget. A fresh
exercise starts a new Journal with a separate allowance.

[Timing and cost measurements](../../docs/research/operations-desk.md)
describe the earlier controlled schedule and the separate free-running
experiments.

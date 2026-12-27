# Walkthrough recordings

The bundled clips came from protected `./scripts/demo` sessions using the
Qwen3.5 Benchmark Agent, Mem0, Qdrant, and the production Workbench flow.
The archive is limited to the fictional scenario runs and their published
checks, comparisons, and repair receipts.

| Scenario | Capture    |
| -------- | ---------- |
| Kestrel  | 2026-12-27 |
| Maple    | 2026-12-25 |
| Cedar    | 2026-12-26 |

Conversation output matches the application transcript and Journal. Each
comparison and subsequent recheck come from the same run. REPLAY and
Workbench follow the same clock, including when the speed changes. At 1×,
the playback follows the recorded timing. Apply and Retry start their
recorded stages when clicked. The full runner makes those calls when
someone runs `./scripts/demo` instead.

Kestrel records an application and recheck for each of its two tested
changes. The Workbench opens each comparison and repair independently.

To update a clip, use `benchmarks.walkthrough.export_preview` with the
scenario key, a completed local run directory, and the destination JSON.
Run the exporter in the Benchmark Agent environment from the repository
root with the same Python path as `scripts/demo`. Review the selected
fixture before publication. The exporter checks the authored scenario and
joins each recorded reply to its Journal outcome. Inspectors can open the
recorded Benchmark Agent requests and responses, along with complete captured
attachments from the fictional scenario. Private logs, provider dispatches,
and credentials stay outside the archive.

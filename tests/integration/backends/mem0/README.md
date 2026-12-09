# Verify native Mem0 behavior

Use these controls to check exact native writes, scoped recall, restart persistence, and failure handling with the reference Target's Mem0 configuration. Use published histories for live debugger evaluation and choose a verified development case for a Workbench demo. Keep native controls and natural fault counts separate. [Benchmark evaluation](../../../../docs/benchmark-evaluation.md) · [Benchmark replay](../../../../examples/reference-agent/README.md)

## Before you begin

- Install Docker with Compose, uv, OpenSSL, and curl.
- For the full suite and extraction probe, run local Ollama with cloud mode disabled and install the pinned extraction and embedding models. The check verifies both model digests. [Set up Ollama](../../../../examples/reference-agent/README.md#before-you-begin) · [Pinned model profile](../../../../examples/reference-agent/model-profile.json)

## Run the controls

From the repository root, run the native checks.

```sh
./scripts/check mem0
```

The launcher starts a dedicated Compose Qdrant service on a system-assigned loopback port. It uses the Target's uv lockfile and temporary SQLite history. The default Ollama endpoint is `http://127.0.0.1:11434`. Export `OLLAMA_URL` to select another loopback port.

The command reports each phase and prints the results directory. The default is a fresh directory under `benchmarks/results/`. To choose a destination, pass a path that doesn't exist inside an existing parent directory. Keep the reports local.

```sh
./scripts/check mem0 /tmp/memscope-native-results
```

- `capture.json` records the confirmed write, valid empty extraction, truncated extraction, recall with a full capture queue, and native deletion followed by a history-write error. It also checks a real same-text update whose completion receipt is withheld from the observer. The native version advances, the caller receives the original error, and the next recall leaves its write reference empty.
- `update.json` records the exact native ID, retained scope, and the creation and update observations. The check compares the observed timestamps to native readback and compares the Qdrant completion IDs with the version reported by scored and unscored queries. Its version transition control checks the original read and confirmed write with a single writer, then verifies that Mem0 can record a stale previous value in SQLite when a second writer commits between them.
- `delete.json` confirms that the updated text and point version survive a Qdrant restart. It checks that the completed deletion's operation ID follows the update in the same single-shard collection, and confirms the point is absent.
- `verify.json` confirms that the point stays absent after a second restart, the ordered SQLite history is intact, and another scope's record remains available.
- `reset.json` checks two scopes in one disposable Mem0 instance and a separate control instance. It verifies the removal of the old Qdrant points, SQLite history and recent messages, empty recall after reopening, and recall of a fresh write. An injected collection deletion failure checks which native state has already changed.
- `snapshot.json` records a quiescent Qdrant snapshot and SQLite backup restored into two writable copies. The manifest binds the exact history prefix, ingestion policy, logical scope, native runtime, model profile, and index settings to the two files. The check rejects different approved inputs, changed artifacts, and an incompatible restored index. It compares point versions, payloads, vectors, history, recent messages, and scoped native recall after extra searches in one copy. It verifies that independent writes leave the other copy, the source, and the frozen artifacts intact and checks a recreated collection under the same name.
- `retention.json` records the ten retained turns after twelve separate writes and after one batch of twelve. It checks the retained data after reopening SQLite and confirms that another scope keeps its own turn and an unused scope returns no turns. For the batch, the report records whether the retained turns match the latest ten in order.
- `continuation.json` records a real Mem0 follow-up in the same session. It compares the extraction requests and native write texts with confirmed-write capture enabled and disabled. The test records the recent messages that reached the follow-up extraction and checks the delivered write observations against the native results.

The launcher removes temporary storage at exit. The reports describe controlled native behavior. [Interpret the capture evidence](../../../../docs/mem0-capture.md)

## Check native baseline restoration

From the repository root, restore the same Qdrant snapshot and SQLite backup twice on disposable storage.

```sh
./scripts/check mem0 --snapshot
```

This check uses controlled embeddings and native Mem0 writes, updates, and recall. It runs without Ollama and does not make a model-quality claim. The report includes the workload and native profile, the manifest identity, and SHA-256 digests and file sizes for the frozen pair. The check verifies cleanup after an index mismatch and an exception inside a restored copy. The launcher removes the temporary artifacts at exit. This proves independence at the Qdrant collection and SQLite history boundaries. Runner job isolation, credentials, and admission have their own checks. [Runner acceptance](../../../../docs/roadmap.md#slices-on-the-path-to-release)

The reference adapter takes the expected manifest digest and workload from a trusted caller. The caller must start with dedicated native stores for the admitted history, authorize the complete files, verify the installed model digests, and keep the stores quiescent through capture. The adapter checks the actual Mem0 settings against the pinned configuration and rejects visible records outside the approved history and sessions. It also rejects unmatched or deleted SQLite history and baselines with a separate Mem0 entity collection. These checks apply to the pinned single-collection layout and do not scrub obsolete storage pages or authorize existing mixed-scope stores.

## Inspect a benchmark extraction

Use the extraction probe to see what the local model returned before Mem0 parsed it and which texts the native store confirmed writing. Prepare one benchmark case on the host, then pass the generated `input.json` to the probe. `PREPARED_INPUT` is the path to that file. `NEW_RESULTS_DIR` is a path that doesn't exist inside an existing parent directory. Use the same pinned local Ollama setup as for the native controls. [Prepare a benchmark task](../../../../benchmarks/README.md#prepare-a-split-or-run-a-task)

```sh
./scripts/check mem0 --extraction PREPARED_INPUT NEW_RESULTS_DIR
```

The probe opens a fresh Qdrant collection and SQLite history on the development host. It ingests the allowed history in session order using the reference Target's native calls. It uses the prepared input and a three-minute execution budget. For each attempted session, `extraction.json` records the unmodified response content, completion reason, schema assessment, available native result count, and confirmed write texts. It includes the input and generated token counts reported by Ollama, with `null` for unavailable counts. Compare those counts with the context window and generation limit used for that run. Compare the expected and attempted session IDs against the separately held provenance file. The report retains confirmed writes when a later native operation fails and shows gaps when the collector drops observations. Use the separate container replay to verify the Target's mount boundary. [Run a reference replay](../../../../examples/reference-agent/README.md#run-a-case)

An empty list is valid. A missing response, a token-limit stop, or a wrong JSON shape must remain visible when you score the frozen sample. The schema check verifies the pinned prompt's fields and types, sequential IDs, and allowed attribution values. Verify meaning, source attribution, and the referenced links against separate evidence. Keep the raw report local.

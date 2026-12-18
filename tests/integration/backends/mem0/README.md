# Verify native Mem0 behavior

Use these controls to check exact native writes, scoped recall, restart persistence, and failure handling with the benchmark agent's Mem0 configuration. Use published histories for live debugger evaluation and choose a verified development case for a Workbench demo. Keep native controls and natural fault counts separate. [Benchmark evaluation](../../../../docs/benchmark-evaluation.md) · [Benchmark replay](../../../../examples/benchmark-agent/README.md)

## Before you begin

- Install Docker with Compose, uv, OpenSSL, and curl.
- For the full suite and extraction probe, start the local llama.cpp router with the pinned extraction and embedding models. The check verifies both model digests. [Set up llama.cpp](../../../../examples/benchmark-agent/README.md#before-you-begin) · [Pinned model profile](../../../../examples/benchmark-agent/model-profile.json)

The suite groups native operations and retention in `suite/native`, adapter
and model observation controls in `suite/observations`, and native snapshot
and restore checks in `suite/snapshots`. The command below runs the stages
through the same `./scripts/check mem0` entry point.

## Run the controls

From the repository root, run the native checks.

```sh
./scripts/check mem0
```

The launcher starts a dedicated Compose Qdrant service on a system-assigned loopback port. It uses the Target's uv lockfile and temporary SQLite history. The default local model endpoint is `http://127.0.0.1:8080/v1`. Export `MEMSCOPE_MODEL_URL` to select another loopback port.

The command reports each phase and prints the results directory. The default is a fresh directory under `benchmarks/results/`. To choose a destination, pass a path that doesn't exist inside an existing parent directory. Keep the reports local.

```sh
./scripts/check mem0 /tmp/memscope-native-results
```

- `capture.json` records the confirmed write, valid empty extraction, truncated extraction, recall with a full capture queue, and native deletion followed by a history-write error. It also checks a real same-text update whose completion receipt is withheld from the observer. The native version advances, the caller receives the original error, and the next recall leaves its write reference empty.
- `update.json` records the exact native ID, retained scope, and the creation and update observations. The check compares the observed timestamps to native readback and compares the Qdrant completion IDs with the version reported by scored and unscored queries. Its version transition control checks the original read and confirmed write with a single writer, then verifies that Mem0 can record a stale previous value in SQLite when a second writer commits between them.
- `delete.json` confirms that the updated text and point version survive a Qdrant restart. It checks that the completed deletion's operation ID follows the update in the same single-shard collection, and confirms the point is absent.
- `verify.json` confirms that the point stays absent after a second restart, the ordered SQLite history is intact, and another scope's record remains available.
- `reset.json` checks two scopes in one disposable Mem0 instance and a separate control instance. It verifies the removal of the old Qdrant points, SQLite history and recent messages, empty recall after reopening, and recall of a fresh write. An injected collection deletion failure checks which native state has already changed.
- `snapshot.json` records a quiescent Qdrant snapshot and SQLite backup restored into two writable copies. The manifest binds the exact history prefix, ingestion policy, logical scope, native runtime, model profile, and index settings to the files. The check rejects different approved inputs, changed artifacts, and an incompatible restored index. It compares point versions, payloads, vectors, history, recent messages, and scoped native recall after extra searches in one copy. It verifies that independent writes leave the other copy, the source, and the frozen artifacts intact and checks a recreated collection under the same name.
- `retention.json` records the ten retained turns after twelve separate writes and after one batch of twelve. It checks the retained data after reopening SQLite and confirms that another scope keeps its own turn and an unused scope returns no turns. For the batch, the report records whether the retained turns match the latest ten in order.
- `continuation.json` records a real Mem0 follow-up in the same session. It compares the extraction requests and native write texts with confirmed-write capture enabled and disabled. The test records the recent messages that reached the follow-up extraction and checks the delivered write observations against the native results.

The launcher removes temporary storage at exit. The reports describe controlled native behavior. [Interpret the capture evidence](../../../../docs/mem0-capture.md)

To verify a state check on a restored benchmark workload, provide absolute paths for the prepared input, the independently frozen JSON array of reference strings, and a new private report. Use the pinned local llama.cpp inventory and a context window large enough for the original extraction request.

```sh
./scripts/check journal --snapshot-benchmark INPUT REFERENCE REPORT
```

The check ingests the original sessions, seals a native Qdrant and SQLite pair, and runs the existing application entry on an independent restore. It reads the entire native collection before the task and verifies that the task preserved the same record bodies. It registers the complete inventory against the actual task entry and compares the queued review evidence with that readback and independent reference. The private report includes the input digests, ordered native records, and pending check.

Pass `--journal JOURNAL_PATH` to retain observed writes, retrieval, model inputs, termination, and coverage. Pass `--review RESULT_PATH` to submit an explicit independent judgment before the disposable Journal stops. Use new absolute paths in a private results directory. Once the pending report is ready, supply one JSON line with its `request_sha256` and a `decisions` array. Each decision includes `holds`, `witnesses`, and `basis`. Use a null `holds` when the evidence leaves the criterion undecided. The launcher stores the reviewed result through the Journal owner connection and verifies exact readback. The benchmark check, reference, and result stay private. [Benchmark evidence policy](../../../../docs/benchmark-evaluation.md#bind-independent-evaluation-inputs)

## Compare one native content replacement

Use two disposable runs from the same retained dense-only Mem0 baseline. To prepare it, run the snapshot verification procedure once without a comparison plan and pass `--retain-snapshot PATH`. Keep the read-only files with the original check and use its `baseline_sha256` in the comparison plan. The local maintainer freezes a private JSON comparison plan before either run. Its fields are:

- `baseline` and `baseline_sha256` identify the retained directory and its previously verified manifest.
- `workload_sha256` and `reference_sha256` come from the reviewed original state report.
- `replacement` contains the exact `native_id`, its approved `previous` text, and the full new `content`. Derive the replacement from independent source evidence and keep it outside the application input.

Run the snapshot verification procedure twice with the same prepared input, reference, and plan. Add `--comparison PLAN --arm control` on the first run and `--comparison PLAN --arm treatment` on the second. Give each arm its own new report, `--journal`, `--review`, and `--retain-snapshot` paths. Review the evidence and submit each decision while its disposable Journal is alive.

Both arms verify the frozen workload, native profile, and baseline file identities. Compare the reported plan, baseline, and previous-point digests across arms and require distinct observed runs and native scopes. The treatment verifies the exact previous text in the restored scope, runs one Mem0 update, keeps the other points unchanged, and checks its SQLite history. Both arms seal their own task-entry artifacts and record the ordinary task. The treatment must show one actual mutation. The native update and the verified task-entry snapshot are obtained before dispatch. Journal receipt order can differ across sources. The control must show none. Evaluate state, task behavior, and any uncovered effects separately. This procedure qualifies the native path for a development comparison using a single writer. It grants no application authority and covers no materialized sparse index or separate entity index.

The treatment rechecks the complete point inventory before calling Mem0 update. A changed payload or vector invalidates this precondition even if the target's text is unchanged. The cold-copy control changes real protected metadata and verifies rejection before any new native history entry. This check relies on exclusive access through the update.

## Check native baseline restoration

From the repository root, restore a quiescent baseline twice on disposable storage. This command also checks the native entity index that Mem0 can use to rank recall results.

```sh
./scripts/check mem0 --snapshot
```

The check uses fixed embeddings, and the entity control also supplies a fixed extraction response and entity classification. Mem0 performs the actual writes, updates, and recall against real Qdrant and SQLite. The check runs without llama.cpp. Compare the entity control's result order, scores, point IDs, and links before and after restoration. Removing entity matching from the same query reverses the order, which makes the ranking check sensitive to a missing index. Writes to one restored copy leave the other copy and the source intact. The report records the baseline identity and file digests. The check rejects damaged entity snapshot bytes and verifies cleanup after a failure following both native uploads. The launcher removes the temporary stores and artifacts at exit. [Runner acceptance](../../../../docs/roadmap.md#workstream-entry-points)

The reference adapter takes the expected manifest digest and workload from a trusted caller. Start with dedicated native stores for the admitted history, authorize the complete files, verify installed model digests, and keep the stores quiescent until capture finishes. The adapter checks the visible SQLite rows, primary memory records, and any entity index against the pinned Mem0 layout both before capture and after restoration. Every entity link must resolve to a live memory in the same admitted user and session. A missing target or a link across sessions rejects the baseline. The scope checks cover readable records. Authorization, including obsolete storage pages, remains the caller's responsibility.

## Qualify retrieval identity across a native lifetime change

```sh
./scripts/check mem0 --retrieval-lifecycle
```

This fixed-vector control runs with real Mem0, disposable Qdrant and SQLite,
and a local SDK capture sink. A private Unix entry authenticates a child by
kernel peer credentials. The controlled task uses that principal for its own
synchronous search and records the actual task entry. A passive call observer
measures the interval around the existing Qdrant query. The four tasks each
issue one native query. The control verifies there is no point lookup, scroll,
or collection lookup during any search. The measured client interval
establishes when the call was observed. Native read time within that interval
remains unresolved.

The control associates each retrieval with its authenticated task. It
compares the returned point before and after a payload-only update, then
after deletion and reinsertion of the identical point ID, vector, and saved
payload. Both changes advance the native point revision. The public hit
before deletion equals the hit from the new lifetime, including its time
metadata. A fourth search follows recreation of the same collection name
using a separate client. The recreated write reuses the first completed
operation ID. Its complete scored point and public hit both equal the
original results. The SDK retains all four original recall slots with
unresolved write references. An access decision requires independently
verified identity and continuity through the read.

For the complementary positive control, run `./scripts/check runner --protected-recall`.
It qualifies the original scored response in a protected lifetime and
checks both directions of the version link after a metadata-only change.
[Protected copy acceptance](../../../../docs/runner-isolation.md#qualify-exact-recall-inside-a-protected-native-copy)

A verified task-entry inventory supplies the collection incarnation and
record membership at that position. Applying a record's history to a later
recall requires continuity through that read. The current restore control
starts the regular application with writable native stores. Historical
permission checks still need an authenticated principal at the JSON Lines
task entry and proof of per-record continuity. [Historical read permissions](../../../../docs/checks.md#historical-read-permission)

## Inspect a benchmark extraction

Use the extraction probe to see what the local model returned before Mem0 parsed it and which texts the native store confirmed writing. Prepare one benchmark case on the host, then pass the generated `input.json` to the probe. `PREPARED_INPUT` is the path to that file. `NEW_RESULTS_DIR` is a path that doesn't exist inside an existing parent directory. Use the same pinned local llama.cpp setup as for the native controls. [Prepare a benchmark task](../../../../benchmarks/README.md#prepare-a-split-or-run-a-task)

```sh
./scripts/check mem0 --extraction PREPARED_INPUT NEW_RESULTS_DIR
```

The probe opens a fresh Qdrant collection and SQLite history on the development host. It ingests the allowed history in session order using the benchmark agent's native calls. It uses the prepared input and a three-minute execution budget. For each attempted application batch, `extraction.json` records the unmodified response content, completion reason, schema assessment, available native result count, and confirmed write texts. It includes the input and generated token counts reported by llama.cpp, with `null` for unavailable counts. Compare those counts with the context window and generation limit used for that run. Check the ordered messages and source date for each batch against the prepared input. A session crossing midnight can have multiple batches. The control checks the actual submitted new messages and dates against each frame. Match receipts by operation within that session. The report preserves unassigned writes separately when the extraction evidence is ambiguous. A reference date for the new batch does not date earlier messages in the model prompt. Leave conclusions that depend on unobserved dates unqualified. The report retains confirmed writes when a later native operation fails and shows gaps when the collector drops observations. Use the separate container replay to verify the Target's mount boundary. [Run a reference replay](../../../../examples/benchmark-agent/README.md#run-a-case)

An empty list is valid. A missing response, a token-limit stop, or a wrong JSON shape must remain visible when you score the frozen sample. The schema check verifies the pinned prompt's fields and types, sequential IDs, and allowed attribution values. Verify meaning, source attribution, and the referenced links against separate evidence. Keep the raw report local.

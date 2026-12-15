# Replay an original benchmark conversation

Run the local preview on an original HaluMem-Medium history prefix using Mem0, Qdrant, SQLite, and Ollama. The ordinary Python application receives bounded JSON Lines requests. It ingests the prepared history, retrieves native memory, assembles model context, and returns the actual application outcome. Use the Journal to trace submitted memory fragments back to their original native recall slots. Browse confirmed writes separately. [Workloads and evidence policy](../../docs/benchmark-evaluation.md)

The launcher registers the sources in the Journal and injects one SDK token into the application. The startup exchange supplies its approved write grants. The SDK observes supported existing memory and model clients and tracks the task at the application's entry. Keep the prepared history and task separate from hidden evaluator files. [SDK setup](../../python/sdk/README.md) · [Source registration](../../docs/journal-contract.md#register-capture-sources)

## Before you begin

- Install the pinned Rust and Node.js versions, pnpm, Docker with Compose, OpenSSL, curl, GNU timeout, and uv. The preview uses Docker host networking to reach Ollama and the other local services. Qualified release experiments use separate restricted networking. [Rust toolchain](../../rust-toolchain.toml) · [Node.js version](../../web/.node-version)
- Save the pinned HaluMem-Medium JSON Lines file in `benchmarks/data/`. Check the publisher terms before use. [Benchmark inputs](../../benchmarks/README.md#get-the-pinned-files)
- Run Ollama locally with cloud mode disabled and at least 16,384 context tokens. If you start the server manually, run this in a separate terminal.

  ```sh
  OLLAMA_NO_CLOUD=1 OLLAMA_CONTEXT_LENGTH=16384 ollama serve
  ```

- Pull the models into Ollama's local store. These tags are required by the pinned preview profile. The launcher checks the installed digests. [Model profile](model-profile.json)

  ```sh
  ollama pull qwen3:4b-instruct
  ollama pull qwen3-embedding:0.6b
  ollama pull qwen3.5:9b
  ```

## Run a case

From the repository root, run the pinned HaluMem development case.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json
```

The launcher uses loopback ports 5700 for MemScope, 55432 for PostgreSQL, and 56333 for Qdrant. Copy `.env.example` to `.env` to change these ports or set `OLLAMA_URL` to another local HTTP origin. Each replay creates a separate database with its own pair of evidence sources. The Journal must bind its configured port and verify both registered sources before the Target starts. If the port is occupied, choose a free `MEMSCOPE_PORT` for this replay.

By default, the launcher generates a fresh PostgreSQL password, separate ingest tokens for the Backend Adapter and Execution Hook, an SDK token, and a Workbench token. Compose mounts the temporary password file in PostgreSQL. The Target starts with the SDK token and Journal origin. Use the Workbench token printed by the launcher to sign in. [Source grants](../../docs/journal-contract.md#register-capture-sources)

The replay supplies available original session dates to the pinned Mem0 extraction configuration. It supplies a question date to the answer step only when permitted by the workload. Native record timestamps reflect actual writes. [Historical date compatibility](../../docs/mem0-feasibility.md#retire-the-historical-date-workaround-after-qualification)

1. Open Workspace, enter the printed **Workbench token**, and select **Open Workspace**. [Open Workspace](http://127.0.0.1:5700/workspace)
2. Open **Evidence**, select **Task result recorded** under **Recorded activity**, and choose **Open latest run** in the Inspector. Inspect the recorded task input, native recall, submitted model context, and result.
3. Compare **Submitted model context** with **Native recall** and select **Open recall event** for the original evidence. The pinned replay sends the first returned hit. Its exact native version remains unresolved. Use **Memory search** to find recorded writes and **Copy evidence link** in the Inspector to share the selected observation.
4. Press Ctrl+C in the launcher terminal to remove the temporary services and data. Ollama keeps the downloaded models.

In **Recorded activity**, open **Memory extraction** to inspect available extraction evidence for the original operation. [Extraction evidence](../../docs/mem0-capture.md#interpret-the-recent-message-window)

The run view shows the outcome the Journal received. Verify answer quality against the independent expectation. An interrupted replay can leave the outcome unknown.

To retain evidence in the checkout, add `--trace-output TRACE_JSON` and `--evaluation-output EVALUATOR_DIR` with new destinations under `benchmarks/results/`. [Independent review](../../benchmarks/README.md#prepare-a-split-or-run-a-task)

The private trace distinguishes the Ollama Python client (`runtime.ollama`) from the server (`runtime.ollama_preflight.server_version`). Before ingestion, the launcher matches the installed model digests against the pinned profile. The required inventory call has a 10-second deadline. Unavailable or malformed inventory and missing, duplicate, or mismatched pinned tags stop the replay. A reported embedding dimension that conflicts with the configured index also stops the replay. The optional server version call has a separate five-second deadline.

Use `runtime.model_digests` and `runtime.ollama_preflight.quantization` to compare the pinned tags across runs. `runtime.ollama_preflight.embedding_dimensions` records the embedding model's advertised size. Unavailable metadata is `null`. These fields describe the inventory at preflight. Verifying actual vector lengths or model use requires separate evidence from the operation.

The owner-only trace includes a `capture_completion` section keyed by the registered Backend Adapter and Execution Hook sources. Each producer reports its last allocated sequence and any known, unconfirmed, or unsettled observations at shutdown. The `journal_delivery_confirmed` field summarizes whether both producers drained. It can be true when they acknowledged gap reports or left attached content missing. Compare those claims to the independent Journal export. A stopped application can leave committed events without a trace. Confirm authenticated attempt coverage separately through Runner evidence. [SDK delivery coverage](../../python/sdk/README.md#qualify-the-attachment)

## Export evidence in batch mode

Use `--journal-output` to export the recorded Journal and close the disposable services after one replay. Use a different free `MEMSCOPE_PORT` if you already have a Workbench open. The launcher keeps the Target exit status and attempts to save committed evidence on failure. An interrupted trace can leave the Run entry unavailable.

```sh
mkdir -p benchmarks/results
MEMSCOPE_PORT=5701 MEMSCOPE_POSTGRES_PORT=0 MEMSCOPE_QDRANT_PORT=0 \
  uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --trace-output benchmarks/results/halumem-trace.json \
  --journal-output benchmarks/results/halumem-journal.json
```

## Offer Bash to the model

Run the Sandbox preflight and start its private listener on the host. Use `--sandbox-socket /absolute/path/bash.sock` with `benchmarks.run` to grant Bash to this replay. The model decides whether scripts, pipelines, or temporary files help with the task. The same answer prompt and original Benchmark inputs apply to both configurations. If the socket is unavailable or belongs to another service, the launcher stops before mounting it. Close the dedicated listener after the replay. [Sandbox setup and limits](../../docs/runner-isolation.md#qualify-the-sandbox)

Open **Tool calls** in the Run detail to inspect the actual operation. For longer approved output, expand **Full recorded tool output** and use **Next part** to read subsequent chunks. The linked event shows the same output under its original observation. [Journal content](../../docs/journal-contract.md#attach-longer-evidence)

## Verify a saved trace

While the example is running, use another terminal to verify the submitted fragment against the original recall slot. Enter the Workbench token when prompted. Pass `--port PORT` for a different port.

```sh
uv run --project examples/reference-agent --locked --no-env-file \
  python examples/reference-agent/tools/verify_trace.py TRACE_JSON
```

To review the Journal after stopping the replay, run this command while the replay is still running and add `--journal-output JOURNAL_JSON`. Create the output directory under `benchmarks/results/` and choose a new filename. The command saves the paginated source events and the available run record before it checks the selected recall. If the context or result evidence is missing, use the saved events to review what was captured.

## Review the result

Keep exports and private evaluation material under ignored `benchmarks/results/` paths. Share a permitted source selector, the tested configuration, and the verification steps. A replay verifies the evidence it captured. Before claiming a memory fault, compare the observed state and behavior with the source fact held by the evaluator. Formal checks require an approved MemSpec rule binding. Bind the approved version of each required independent input to the actual subject. Use a qualified native experiment for repair. [Benchmark review](../../benchmarks/README.md#interpret-the-evidence) · [Architecture](../../docs/architecture.md)

# Run the Benchmark Agent

Run the local preview on an original HaluMem-Medium history prefix using Mem0, Qdrant, SQLite, and llama.cpp. The ordinary Python application receives bounded JSON Lines requests. It ingests the prepared history, retrieves native memory, assembles model context, and returns the actual application outcome. Use the Journal to trace submitted memory fragments back to their original native recall slots. Browse confirmed writes separately. [Workloads and evidence policy](../../docs/benchmark-evaluation.md)

The launcher registers the sources in the Journal and injects one SDK token into the application. The startup exchange supplies its approved write grants. The SDK observes supported existing memory and model clients and tracks the task at the application's entry. Keep the prepared history and task separate from hidden evaluator files. [SDK setup](../../python/sdk/README.md) · [Source registration](../../docs/journal-contract.md#register-capture-sources)

The [model profile](model-profile.json) allows up to 512 local output
tokens per answer model call. Both experiment copies use the same limit.
A reply reaching the configured limit fails the task. Never use a partial
answer as evidence of a successful task. The limit is separate from
subscription usage for review and investigation.

## Before you begin

- Install the pinned Rust and Node.js versions, pnpm, Docker with Compose, OpenSSL, curl, GNU timeout, uv, and `llama-server` from llama.cpp. The preview connects to host services on loopback. Qualified experiments use restricted networking. [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)
- Save the pinned HaluMem-Medium JSON Lines file in `benchmarks/data/`. Check the publisher terms before use. [Benchmark inputs](../../benchmarks/README.md#get-the-pinned-files)
- Place the three pinned GGUF files in `~/.local/share/llama.cpp/models/` or pass their directory with `--model-dir`. The profile lists exact filenames, hashes, and context limits. Start the loopback router in another terminal from the repository root. [Model profile](model-profile.json)

  ```sh
  cd examples/benchmark-agent
  uv run --locked --no-env-file python -m tools.serve_models
  ```

  The router loads models on demand. It uses the CPU for embeddings and keeps at most two models loaded to limit device memory. It uses at most four inference threads by default to avoid CPU and swap contention on small hosts; pass `--threads 1` through `--threads 64` to tune that local resource bound. It listens at `http://127.0.0.1:8080/v1`. Keep the runtime on a trusted machine. Generation uses the embedded chat template and the pinned GGUF quantization. Embeddings use last-token pooling and a matching 1,024-dimensional Qdrant collection.

  Download the matching GGUF files if you do not already have them. Use the filenames from the model profile, including capitalization. The launcher verifies SHA-256 before loading. [Extraction GGUF mirror](https://huggingface.co/fzhnk/qwen3-4b-instruct-2507-gguf/blob/main/qwen3-4b-instruct-2507-q4_K_M.gguf) · [Qwen embedding GGUF](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/blob/main/Qwen3-Embedding-0.6B-Q8_0.gguf) · [Answer GGUF artifact](https://registry.ollama.ai/v2/library/qwen3.5/blobs/sha256:02d45dc1cf451ba2475ac33b301c2dd8f985abe4c182ce04a1f2f5bf0260278d)

## Run a case

From the repository root, run the pinned HaluMem development case.

```sh
PYTHONPATH=python/runner/src uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json
```

The launcher uses loopback ports 5700 for MemScope, 55432 for PostgreSQL, and 56333 for Qdrant. Copy `.env.example` to `.env` to change these ports or set `MEMSCOPE_MODEL_URL` to another loopback HTTP URL ending in `/v1`. Each replay creates a separate database with its own pair of evidence sources. The Journal must bind its configured port and verify both registered sources before the Target starts. If the port is occupied, choose a free `MEMSCOPE_PORT` for this replay.

The development manifest allows eight minutes for the original history and one task on a local machine. Three extraction calls in the pinned case each submitted about eight thousand prompt tokens in the verified run. The router disables cross-request prompt caching, and the application has a separate per-task deadline.

By default, the launcher generates a fresh PostgreSQL password, separate ingest tokens for the Backend Adapter and Execution Hook, an SDK token, and a Workbench token. Compose mounts the temporary password file in PostgreSQL. The Target starts with the SDK token and Journal origin. Use the Workbench token printed by the launcher to sign in. [Source grants](../../docs/journal-contract.md#register-capture-sources)

The replay supplies available original session dates to the pinned Mem0 extraction configuration. It supplies a question date to the answer step only when permitted by the workload. Native record timestamps reflect actual writes. [Historical date compatibility](../../docs/mem0-feasibility.md#retire-the-historical-date-workaround-after-qualification)

1. Open the Workbench, enter the printed **Workbench token**, and select **Open Workbench**. [Open Workbench](http://127.0.0.1:5700/workbench)
2. Select **Browse activity**, open **Task result recorded**, and choose **Open latest run** in the Inspector. Inspect the recorded task input, native recall, submitted model context, and result.
3. Compare **Submitted model context** with **Native recall** and select **Open recall event** for the original evidence. The pinned replay sends the first returned hit. Its exact native version remains unresolved. Use **Memory search** to find recorded writes and **Copy evidence link** in the Inspector to share the selected observation.
4. Press Ctrl+C in the launcher terminal to remove the temporary services and data. Stop the model router separately when no other local run needs it.

In **Recorded activity**, open **Memory extraction** to inspect available extraction evidence for the original operation. [Extraction evidence](../../docs/mem0-capture.md#interpret-the-recent-message-window)

The run view shows the outcome the Journal received. Verify answer quality against the independent expectation. An interrupted replay can leave the outcome unknown.

To retain evidence in the checkout, add `--trace-output TRACE_JSON` and `--evaluation-output EVALUATOR_DIR` with new destinations under `benchmarks/results/`. [Independent review](../../benchmarks/README.md#prepare-a-split-or-run-a-task)

The launcher checks the selected llama.cpp presets and hashes their configured local GGUF files before starting the Target. The private trace records the qualified file hashes, OpenAI client and Agents SDK versions, application profile, and actual request and outcome. The model inventory describes configured artifacts. Native embedding tests verify the vector dimension with a real request.

Agents SDK stores the task conversation in an attempt-local SQLiteSession keyed by history and session. Each static QA gets a fresh session. A continuing task can reuse its session when the workload permits it. Current Mem0 recall is supplied transiently at each model call, so conversation history does not cache injected recall. The benchmark runner and the Journal keep their existing JSON Lines and evidence interfaces.

The owner-only trace includes a `capture_completion` section keyed by the registered Backend Adapter and Execution Hook sources. Each producer reports its last allocated sequence and any known, unconfirmed, or unsettled observations at shutdown. The `journal_delivery_confirmed` field summarizes whether both producers drained. It can be true when they acknowledged gap reports or left attached content missing. Compare those claims to the independent Journal export. A stopped application can leave committed events without a trace. Confirm authenticated attempt coverage separately through Runner evidence. [SDK delivery coverage](../../python/sdk/README.md#qualify-the-attachment)

## Export evidence in batch mode

Use `--journal-output` to export the recorded Journal and close the disposable services after one replay. Use a different free `MEMSCOPE_PORT` if you already have a Workbench open. The launcher keeps the Target exit status and attempts to save committed evidence on failure. An interrupted trace can leave the Run entry unavailable.

```sh
mkdir -p benchmarks/results
MEMSCOPE_PORT=5701 MEMSCOPE_POSTGRES_PORT=0 MEMSCOPE_QDRANT_PORT=0 \
  PYTHONPATH=python/runner/src uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --trace-output benchmarks/results/halumem-trace.json \
  --journal-output benchmarks/results/halumem-journal.json
```

## Offer Bash to the model

Run the Sandbox preflight and start its private listener on the host. Use `--sandbox-socket /absolute/path/bash.sock` with `benchmarks.run` to grant Bash to this replay. Both configurations use the same base instructions and original Benchmark inputs. Granting Bash adds a general instruction to use available tools when helpful. If the socket is unavailable or belongs to another service, the launcher stops before mounting it. Close the dedicated listener after the replay. [Sandbox setup and limits](../../docs/runner-isolation.md#qualify-the-sandbox)

Open **Tool calls** in the Run detail to inspect the actual operation. For longer approved output, expand **Full recorded tool output** and use **Next part** to read subsequent chunks. The linked event shows the same output under its original observation. [Journal content](../../docs/journal-contract.md#attach-longer-evidence)

## Verify a saved trace

While the example is running, use another terminal to verify the submitted fragment against the original recall slot. Enter the Workbench token when prompted. Pass `--port PORT` for a different port.

```sh
uv run --project examples/benchmark-agent --locked --no-env-file \
  python examples/benchmark-agent/tools/verify_trace.py TRACE_JSON
```

To review the Journal after stopping the replay, run this command while the replay is still running and add `--journal-output JOURNAL_JSON`. Create the output directory under `benchmarks/results/` and choose a new filename. The command saves the paginated source events and the available run record before it checks the selected recall. If the context or result evidence is missing, use the saved events to review what was captured.

## Review the result

Keep exports and private evaluation material under ignored `benchmarks/results/` paths. Share a permitted source selector, the tested configuration, and the verification steps. A replay verifies the evidence it captured. Before claiming a memory fault, compare the observed state and behavior with the source fact held by the evaluator. Formal checks require a registered check approval. Bind the approved version of each required independent input to the actual subject. Use a qualified native experiment for repair. [Benchmark review](../../benchmarks/README.md#interpret-the-evidence) · [Architecture](../../docs/architecture.md)

# Replay an original benchmark conversation

Run the local development preview on an original HaluMem-Medium history prefix using Mem0 and LangChain. Follow the selected recall from the actual model request to its observed native write in the Journal. Use the benchmark policy for formal evaluation, required coverage, and qualified Runner experiments. [Workloads and evidence policy](../../docs/benchmark-evaluation.md)

The example exercises the same SDK boundaries you can use in your own Target. It calls `record_write()` after a confirmed Qdrant write. Its task entry creates `TaskCapture` to connect the model request and result. [Mem0 write adapter](replay/memory/writes.py) · [Task entry point](run.py) · [SDK setup](../../python/sdk/README.md)

LangChain runs the agent. Pydantic validates the model profile and the structured answer. The replay keeps [memory operations](replay/memory/), [model calls and their evidence](replay/model/), and [isolated tools](replay/tools/) in separate packages.

The launcher generates a private capture file for the Journal and mounts it read-only into the Target. The SDK uses it to open the backend and execution queues. The launcher supplies the approved Mem0 observation profile. The adapter includes a matching profile in the saved trace after checking the loaded client. Read the current registration through the preview HTTP or MCP interface while the replay is running. [Capture registration](../../docs/journal-contract.md#register-capture-sources)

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
  --manifest benchmarks/manifests/dev-halumem.json --backend mem0
```

The launcher uses loopback ports 5700 for MemScope, 55432 for PostgreSQL, and 56333 for Qdrant. Copy `.env.example` to `.env` to change these ports or set `OLLAMA_URL` to another local HTTP origin. Each replay creates a separate database with its own pair of evidence sources.

By default, the launcher generates a fresh PostgreSQL password, separate ingest tokens for the Backend Adapter and Execution Hook, and a workbench read token. Compose mounts the temporary password file in PostgreSQL. The Target receives only the two ingest tokens. Use the read token printed by the launcher to open the workbench. [Source grants](../../docs/journal-contract.md#register-capture-sources)

The replay uses available source session dates for extraction. The answer model gets a question date only when the dataset supplies one. Native record timestamps reflect when Mem0 writes each record. [Historical date compatibility](../../docs/mem0-feasibility.md#retire-the-historical-date-workaround-after-qualification)

1. Open [Workspace](http://127.0.0.1:5700/workspace), enter the printed **Journal read token**, and select **Open Workspace**.
2. Open **Evidence**, select **Task result recorded** under **Recorded activity**, and choose **Open run** in the Inspector. Inspect the recorded task input, native recall, submitted model context, and result.
3. In **Submitted model context**, select **Open submitted version** when the Journal verified its exact reference. The pinned replay sends the first returned hit. **Evidence lookup** also searches recorded memory or opens a known reference.
4. Press Ctrl+C in the launcher terminal to remove the temporary services and data. Ollama keeps the downloaded models.

In **Recorded activity**, open **Memory extraction** to inspect available extraction evidence for the original operation. [Extraction evidence](../../docs/mem0-capture.md#interpret-the-recent-message-window)

The run view shows the outcome the Journal received. Verify answer quality against the independent expectation. An interrupted replay can leave the outcome unknown.

To retain evidence in the checkout, add `--trace-output TRACE_JSON` and `--evaluation-output EVALUATOR_DIR` with new destinations under `benchmarks/results/`. [Independent review](../../benchmarks/README.md#prepare-a-split-or-run-a-task)

The owner-only trace includes a `capture_completion` section keyed by the registered Backend Adapter and Execution Hook sources. Each producer reports its last allocated sequence and any known, unconfirmed, or unsettled observations at shutdown. The existing `journal_delivery_confirmed` field summarizes whether both producers drained. It can be true when they acknowledged gap reports or left attached content missing. Compare those claims to the independent Journal export. A replay can exit before it produces a trace, leaving the closing boundary unknown even when the Journal holds individual events. The preview uses a task RunId. Authenticated Runner attempt manifests and Core coverage verification are separate steps. [SDK delivery coverage](../../python/sdk/README.md#delivery-coverage)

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

## Run with isolated Bash

The default `--mode direct` uses LangChain's Ollama client for the single-request control. Use `--mode tools` to let the LangChain agent choose Bash. The task determines whether the agent calls Bash. The example uses a fresh output filename.

```sh
mkdir -p benchmarks/results
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json --mode tools \
  --trace-output benchmarks/results/bash-replay.json
```

This profile exercises the local isolated tool boundary. The launcher starts a separate Docker container for Bash. It uses a non-root account, a read-only root filesystem, private process and network namespaces, and a 32 MiB memory-backed workspace. The shell container receives no host directory, Docker socket, or Target credential. The reference Target sends commands to the launcher-owned Worker through a private socket that the shell container cannot access.

The Worker allows up to three commands per Run, with a 12-second deadline and 4 KiB each for standard output and standard error. Docker limits the shell container to one CPU, 256 MiB of memory, and 64 processes. The launcher confirms container removal before leaving the Workbench open for review. This container isolation uses the host Linux kernel. [Docker rootless mode](https://docs.docker.com/engine/security/rootless/) · [Docker network isolation](https://docs.docker.com/engine/network/drivers/none/)

The Journal shows the authorized memory fragment from each observed Ollama request and the final answer. A separate invocation identity distinguishes successive requests with identical memory. The private trace contains tool receipts and links each recorded request to its Journal event when capture was admitted.

## Verify a saved trace

While the example is running, use another terminal to verify the recorded recall slot and original capture. Enter the read token when prompted. Pass `--port PORT` for a different port.

```sh
uv run --project examples/reference-agent --locked --no-env-file \
  python examples/reference-agent/tools/verify_trace.py TRACE_JSON
```

To review the Journal after stopping the replay, run this command while the replay is still running and add `--journal-output JOURNAL_JSON`. Create the output directory under `benchmarks/results/` and choose a new filename. The command saves the paginated source events and the available run record before it checks the selected recall. For a tool-enabled trace it also checks whether each observed receipt reached a subsequent model request. If the context or result evidence is missing, use the saved events to review what was captured.

## Review the result

Keep exports and private evaluation material under ignored `benchmarks/results/` paths. Share a permitted source selector, the tested configuration, and the verification steps. A replay verifies the evidence it captured. Apply an independent criterion to assess the actual state and behavior before claiming a memory fault. Use the versioned MemSpec contract for formal checks and a qualified native experiment for repair. [Benchmark review](../../benchmarks/README.md#interpret-the-evidence) · [Architecture](../../docs/architecture.md)

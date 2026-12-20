# MemScope

Trace how an assistant turned an operator's note into a memory, test the effect on its answers and decide whether to apply one verified edit.

## Try a repair from an empty Workbench

Install the [walkthrough prerequisites](benchmarks/walkthrough/README.md#start).
Run this in an interactive terminal at the repository root.

```sh
./scripts/demo
```

Open **Agent replay** from the launcher and choose **Start simulation**.
The fictional application records a shift of notes and questions. The
[walkthrough](benchmarks/walkthrough/README.md#follow-the-evidence) uses
your signed-in Codex account to check changed wording, propose a repair
and evaluate separate Mem0 copies. It may spend Credits. To examine the
evidence, open the Workbench from the desk and enter the temporary token.
The [cost and timing study](docs/research/operations-desk.md) explains
what can be detected before a customer asks a question.
Only **Approve and apply** permits a change to the stopped test instance.
**Decline** leaves it untouched. Press Ctrl+C to release the services.

## Run the local preview

Install the pinned Rust and Node.js versions, pnpm, Docker with Compose, and uv. Download the pinned HaluMem-Medium source file and start llama.cpp with the pinned local models from the example setup. [Example prerequisites](examples/benchmark-agent/README.md#before-you-begin)

Run the example from the repository root.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json
```

Open the Workbench and enter the token printed in the terminal. Select **Traces**, then open a task to see its request, result, and memory evidence in the Inspector. Select a model request to inspect submitted memory and its observed source. Open **Memory activity** to browse backend observations separately. Press Ctrl+C in the launcher terminal to stop the example. [Open Workbench](http://127.0.0.1:5700/workbench)

## Use the preview API

Check that the server can read the Journal.

```sh
curl --fail-with-body http://127.0.0.1:5700/v1/health
```

To read a version, call `GET /v1/memory-versions/{version_id}` with the Workbench token as a bearer credential. From a trusted local MCP client, connect to `http://127.0.0.1:5700/mcp` using Streamable HTTP and the same credential. Use `search_memories` to find a typed version reference, then open it with `inspect_evidence`. [Journal API fields](docs/journal-contract.md#journal-api)

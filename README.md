# MemScope

## Try a repair from an empty Workbench

Install the [walkthrough prerequisites](benchmarks/walkthrough/README.md#start).
Run this in an interactive terminal at the repository root.

```sh
./scripts/demo
```

Open [Setup](http://127.0.0.1:5700/setup) with the temporary token.
Follow [the walkthrough](benchmarks/walkthrough/README.md#follow-the-evidence)
to connect the SDK, choose an incident, review a memory write and test a
repair on a disposable copy.

## Run the local preview

Install the pinned Rust and Node.js versions, pnpm, Docker with Compose, and uv. Download the pinned HaluMem-Medium source file and start llama.cpp with the pinned local models from the example setup. [Example prerequisites](examples/benchmark-agent/README.md#before-you-begin)

Run the example from the repository root.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json
```

Open the Workbench and enter the token printed in the terminal. Select **Browse activity**, open **Task result recorded**, and follow **Open latest run** in the Inspector. Select a model request to inspect submitted memory and its observed source. Press Ctrl+C in the launcher terminal to stop the example. [Open Workbench](http://127.0.0.1:5700/workbench)

## Use the command line

List the available commands from the repository root.

```sh
cargo run --locked -p memscope-cli -- --help
```

## Use the preview API

Check that the server can read the Journal.

```sh
curl --fail-with-body http://127.0.0.1:5700/v1/health
```

To read a version, call `GET /v1/memory-versions/{version_id}` with the Workbench token as a bearer credential. From a trusted local MCP client, connect to `http://127.0.0.1:5700/mcp` using Streamable HTTP and the same credential. Use `search_memories` to find a typed version reference, then open it with `inspect_evidence`. [Journal API fields](docs/journal-contract.md#journal-api)

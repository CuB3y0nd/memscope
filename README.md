# MemScope

## Run the local preview

Install the pinned Rust and Node.js versions, pnpm, Docker with Compose, and uv. Download the pinned HaluMem-Medium source file and pull the local Ollama models listed in the example setup. [Example prerequisites](examples/reference-agent/README.md#before-you-begin)

Run the example from the repository root.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json --backend mem0
```

Open [Workspace](http://127.0.0.1:5700/workspace) and enter the Journal read token printed in the terminal. In **Evidence**, open a recorded task result and follow **Open run** into the Inspector. Select a submitted model request to see the memory actually included. The browser session survives refresh. Press Ctrl+C in the launcher terminal to stop the example.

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

To read a version, call `GET /v1/memory-versions/{version_id}` with the read token as a bearer credential. From an MCP client, connect to `http://127.0.0.1:5700/mcp` using Streamable HTTP and the same credential. Use `search_memories` to find a typed version reference, then open it with `inspect_evidence`. [Journal API fields](docs/journal-contract.md#journal-api)

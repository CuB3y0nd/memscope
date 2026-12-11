# MemScope

## Run the local preview

Install the pinned Rust and Node.js versions, pnpm, Docker with Compose, and uv. Download the pinned HaluMem-Medium source file and pull the local Ollama models listed in the example setup. [Example prerequisites](examples/reference-agent/README.md#before-you-begin)

Run the example from the repository root.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json --backend mem0
```

Open the printed address and enter the read token from the terminal. The default address is [http://127.0.0.1:5700](http://127.0.0.1:5700). Under **Timeline**, open the task result and select **Open Run Inspector**. Follow **Open observed version** to see the memory that reached the model request. Press Ctrl+C in the launcher terminal to stop the example.

## Use the preview API

Check that the server can read the Journal.

```sh
curl --fail-with-body http://127.0.0.1:5700/v1/health
```

To read a version, call `GET /v1/memory-versions/{version_id}` with the read token as a bearer credential. From an MCP client, connect to `http://127.0.0.1:5700/mcp` using Streamable HTTP and the same credential. Copy a version ID from the workbench and pass it to `inspect_memory`. [Journal API fields](docs/journal-contract.md#journal-api)

## Inspect a historical reference locally

You can also resolve a historical reference from a trusted local fixture without running the server.

```sh
memory_ref='{
  "key": {
    "source_id": "configuration-memory",
    "native_key": {"kind": "id", "id": "deployment-region"}
  },
  "version_id": "earlier-observation"
}'
cargo run --locked --bin memscope -- memory inspect \
  --fixture crates/memscope-server/tests/fixtures/historical-memory.json \
  --reference "$memory_ref"
```

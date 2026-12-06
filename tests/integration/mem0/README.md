# Verify native Mem0 behavior

Use these controls to check exact native writes, scoped recall, restart persistence, and failure handling with the reference Target's Mem0 configuration. Use published histories when evaluating model quality or preparing a workbench demo. [Benchmark replay](../../../examples/conversation-agent/README.md)

## Before you begin

- Install Docker with Compose, uv, OpenSSL, and curl.
- Run local Ollama with cloud mode disabled and the pinned extraction and embedding models installed. The check verifies both model digests. [Set up Ollama](../../../examples/conversation-agent/README.md#before-you-begin) · [Pinned model profile](../../../examples/conversation-agent/model-profile.json)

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

- `capture.json` records the confirmed write, valid empty extraction, truncated extraction, recall with a full capture queue, and native deletion followed by a history-write error.
- `update.json` records the exact native ID and retained scope after update.
- `delete.json` confirms that the updated text was recalled after restarting Qdrant and that native deletion removed the point.
- `verify.json` confirms that the point stays absent after a second restart, the ordered SQLite history is intact, and another scope's record remains available.

The launcher removes temporary storage at exit. The reports describe controlled native behavior. [Interpret the capture evidence](../../../docs/mem0-capture.md)

# MemScope

MemScope is a memory debugger for engineers building agents with persistent, cross-session memory. Its first reference scenario follows a customer-support agent that denies an eligible request after a Basic-to-Pro upgrade. The debugging workflow traces the memory version the agent actually used, checks the decision against independent facts, and validates a candidate repair on an isolated copy.

The repository provides a local historical evidence inspector and a runnable example that traces a real Mem0 write and recall through the PostgreSQL Journal.

## Trace a real memory

Run the fictional customer-support example to see what Mem0 saved and which exact version a later support session recalled. [Run the local Journal demo](examples/customer-support/README.md)

## Inspect a historical version

From the repository root, use the Rust toolchain pinned in `rust-toolchain.toml` and run the inspector against the synthetic Basic-to-Pro fixture.

```sh
memory_ref='{
  "key": {
    "source_id": "support-memory",
    "native_key": {"kind": "id", "id": "subscription"}
  },
  "version_id": "basic-observation"
}'
cargo run --locked -p memscope-server -- inspect-memory \
  tests/contracts/historical-memory.json "$memory_ref"
```

The JSON result identifies `basic-observation`, the capture event `subscription-created`, and the captured plan `Basic`. The fixture also contains the later `pro-observation`. Requesting a version absent from the fixture exits with an error. Treat the input as a local, trusted development fixture.

[Repository license](LICENSE)

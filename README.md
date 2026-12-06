# MemScope

MemScope is a memory debugger for engineers building agents with persistent, cross-session memory. Its first reference scenario follows a customer-support agent that denies an eligible request after a Basic-to-Pro upgrade. The debugging workflow traces the memory version the agent actually used, checks the decision against independent facts, and validates a candidate repair on an isolated copy.

The repository provides a Rust workspace and a local historical evidence inspector. The Mem0 integration, PostgreSQL Journal, Dashboard, and Runner are development milestones.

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

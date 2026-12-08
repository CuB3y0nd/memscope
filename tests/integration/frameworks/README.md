# Verify SDK capture in two agent frameworks

From the repository root, run the locked compatibility tests.

```sh
./scripts/check frameworks
```

The suite runs LangChain with Qdrant local mode and PydanticAI with SQLite. Both use deterministic model responses and the same application-owned capture calls. Each test starts with disposable native state.

For each framework, the suite compares native calls, results, and state with capture enabled and disabled. It checks a write while evidence delivery is blocked, a native failure without a recorded commit, and a recall that executes exactly once. The SQLite recall also advances its native access counter exactly once.

The compatibility environment is separate from the SDK and the reference workload. To check the actual submitted Ollama requests and the tool path with Mem0, run the [reference workload](../../../examples/conversation-agent/README.md).

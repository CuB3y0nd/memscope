# Verify LangChain memory observation

Run from the repository root.

```sh
./scripts/check langchain
```

The suite invokes a real LangChain Agent using `create_agent` and `ToolRuntime`. The chat model supplies one deterministic tool call and a fixed final response. The saved notes live in Qdrant local mode or SQLite. Each run starts with disposable backend state.

The application owns the backend and supplies the collector and session through runtime context. Six cases compare capture enabled and disabled across both backends. They cover successful writes while the exporter is blocked, failed native writes with no captured mutation, and one native recall with the original arguments and result. The recall checks require one Qdrant query and one SQLite transaction that advances the backend's access counter exactly once. [Test tool](test_write_observation.py) · [LangChain tool testing](https://docs.langchain.com/oss/python/langchain/test/unit-testing)

The test dependencies are locked separately from the SDK and Reference Target. This check verifies memory operations in the tool loop. The live Mem0 replay tests the submitted model request and its recall origin. [Reference Target](../../../examples/conversation-agent/README.md)

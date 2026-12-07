# Verify LangChain write observation

Run from the repository root.

```sh
./scripts/check langchain
```

The suite invokes a real LangChain Agent using `create_agent` and `ToolRuntime`. The chat model supplies one deterministic tool call and a fixed final response. The saved notes live in Qdrant local mode or SQLite. Each run starts with disposable backend state.

The tool adds one SDK call after the native write has succeeded. The application owns the backend and passes the collector and session through runtime context. Compare capture enabled and disabled for native calls and arguments, tool and agent output, persisted state, and native errors. The exporter is held while the tool and Agent complete. A failed native write produces zero mutation events. [Test tool](test_write_observation.py) · [LangChain tool testing](https://docs.langchain.com/oss/python/langchain/test/unit-testing)

The test dependencies are locked separately from the SDK and Reference Target. This check verifies write capture in the tool loop. Provider payload and context-origin verification use a separate live path.

# MemScope Python SDK

Connect the SDK to an existing write boundary in your application. Use the record identity and text that the backend actually committed. Pass native creation and modification times when the same boundary exposes them and your capture policy permits them. The SDK accepts ISO 8601 timestamps with an offset and omits unavailable times.

Use the same collector in an Agent framework or a custom application. A Backend Adapter translates evidence at the native operation boundary, and an Execution Hook connects evidence at the existing task and model client boundaries. Keep your application lifecycle and memory client in place. Prepared benchmark inputs belong to the reference Target. The SDK accepts captured evidence through the shared Memory IR. [Capture architecture](../../docs/architecture.md#capture-evidence-during-existing-target-operations)

Add the local SDK to your Python environment with `uv add --editable PATH_TO_MEMSCOPE/python/sdk`. Replace `PATH_TO_MEMSCOPE` with the path to this repository. The reference Target pins the SDK as a local package. [Reference Target](../../examples/conversation-agent/README.md)

```python
from memscope import Collector, http_delivery

collector = Collector(http_delivery(journal_url, ingest_token))
```

Create one collector at application startup. At the approved commit boundary, pass the values already available to your adapter.

```python
capture_id = collector.record_write(
    native_id,
    committed_text,
    session_id=session_id,
    created_at=native_created_at,
    updated_at=native_updated_at,
)
```

Delivery runs on a bounded background worker. A returned capture ID identifies the queued observation. Check delivery and close the collector at application shutdown after producers have stopped. Keep the native operation's arguments, return value, and exception path intact. Use an explicit observation at the commit boundary for each supported client. The reference adapter reads the Mem0 record fields from the Qdrant point already present in a confirmed write. Use `record_write` in new integrations. Existing preview integrations can continue calling `offer_write`. [Reference adapter](../../examples/conversation-agent/replay/writes.py) · [LangChain with Qdrant and SQLite](../../tests/integration/langchain/README.md)

The current write method captures textual Mem0 records. For another backend, verify its actual commit receipt, native identity, and available fields before adding its adapter. Introduce shared fields when a verified integration needs their semantics.

In the MVP design, register Backend Adapter and Execution Hook capabilities for each source, version, and authorized scope. Core reads the registered configuration and matches its verified evidence against the check's requirements. Verify each boundary with an isolated positive and negative case before enabling it. Missing evidence limits Coverage. Capture, active experiments, and native edits have separate grants. The current preview registers a local Journal source, and the broader capture registration is part of the next delivery slice. [Capture architecture](../../docs/architecture.md#capture-evidence-during-existing-target-operations)

The queue and exporter failure handling follow the same design principles as OpenTelemetry. The SDK uses its own Journal protocol, and the integration keeps the underlying client call and result intact. [OpenTelemetry error handling](https://opentelemetry.io/docs/specs/otel/error-handling/) · [OpenTelemetry queue limits](https://opentelemetry.io/docs/specs/otel/trace/sdk/#batching-processor) · [wrapt wrapper semantics](https://wrapt.readthedocs.io/en/master/wrappers.html)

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

Delivery runs on a bounded background worker. A returned capture ID identifies the queued observation. Check delivery and close the collector at application shutdown after producers have stopped. Keep the native operation's arguments, return value, and exception path intact. Use an explicit observation at the commit boundary for each supported client. The reference adapter reads the Mem0 record fields from the Qdrant point already present in a confirmed write. [Reference adapter](../../examples/conversation-agent/replay/writes.py) · [LangChain with Qdrant and SQLite](../../tests/integration/langchain/README.md)

`record_write()` accepts textual memory records from any adapter that can confirm a native write. When you add an adapter, verify the backend's commit receipt, native identity, and available fields.

## Record a recall and its use

After the native search returns, pass the already materialized result as a plain list or tuple of `RecallHit` values. Include each hit's native ID, captured text, and the original mutation event ID when known. Use `None` for an unknown mutation. `record_recall()` preserves order, duplicate hits, and empty results. The SDK leaves lazy results unconsumed and records a capture gap for unsupported input.

```python
recall_id = collector.record_recall(query, hits, session_id=session_id)
```

Create a `TaskCapture` when the task begins. At the model client boundary, pass the fragment from the assembled request to `record_context()`. Supply `origin` only if your integration mapped the fragment to a specific recall slot. Record the actual task output with `record_result()`. Both observations share the task's `run_id`.

```python
from memscope import TaskCapture

task = TaskCapture(collector, session_id)
# At the model client boundary
task.record_context(submitted_fragment, origin=selected_slot)
# After the task returns
task.record_result(model_name, task_output)
```

`selected_slot` is a `RecallSlot` with the `event_id` returned by `record_recall()`, its zero-based `position`, and the selected `native_id`. Pass `None` when the origin is unavailable. Recording returns the queued event ID or `None` when capture cannot queue the observation. The local preview resolves these links within one registered Journal source. [Reference Target](../../examples/conversation-agent/run.py) · [Capture architecture](../../docs/architecture.md#capture-evidence-during-existing-target-operations)

The queue and exporter failure handling follow the same design principles as OpenTelemetry. The SDK uses its own Journal protocol, and the integration keeps the underlying client call and result intact. [OpenTelemetry error handling](https://opentelemetry.io/docs/specs/otel/error-handling/) · [OpenTelemetry queue limits](https://opentelemetry.io/docs/specs/otel/trace/sdk/#batching-processor) · [wrapt wrapper semantics](https://wrapt.readthedocs.io/en/master/wrappers.html)

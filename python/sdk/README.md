# MemScope Python SDK preview

Use these APIs to attach the development SDK to existing Target boundaries. At a write boundary, call the SDK after the native commit is confirmed. Use the record identity and text that the backend actually committed. Pass native creation and modification times when the same boundary exposes them and your capture policy permits them. The SDK accepts ISO 8601 timestamps with an offset and omits unavailable times.

Use the SDK in an Agent framework or a custom application. A Backend Adapter translates evidence at the native operation boundary, and an Execution Hook captures evidence at the existing task and model client boundaries. Keep your application lifecycle and memory client in place. [Capture architecture](../../docs/architecture.md#capture-evidence-during-existing-target-operations)

Add the local SDK to your Python environment with `uv add --editable PATH_TO_MEMSCOPE/python/sdk`. Replace `PATH_TO_MEMSCOPE` with the path to this repository. The reference Target pins the SDK as a local package. [Reference Target](../../examples/reference-agent/README.md)

```python
from memscope import CaptureConfig

backend, execution = CaptureConfig.load().connect()
```

For local development, load the deployment's capture file once at application startup. The SDK uses `memscope-capture.json` from the working directory by default. A launcher can supply a different path, or the application can pass a path to `CaptureConfig.load()`. The file provides the Journal origin and the two separately scoped credentials. Use the backend collector at the existing native memory boundary and the execution collector at the existing task boundary. At the approved commit boundary, pass the values already available to your adapter. [Local source registration](../../docs/journal-contract.md#register-capture-sources)

```python
capture_id = backend.record_write(
    native_id,
    committed_text,
    session_id=session_id,
    created_at=native_created_at,
    updated_at=native_updated_at,
)
```

Delivery runs on a bounded background worker. A returned capture ID identifies the queued observation. Close both collectors and check delivery at application shutdown after producers have stopped. Keep the native operation's arguments, return value, and exception path intact. The reference adapter calls `record_write()` with the Qdrant point already present in a confirmed write. [Reference adapter](../../examples/reference-agent/replay/memory/writes.py) · [LangChain and PydanticAI compatibility checks](../../tests/integration/frameworks/README.md)

`record_write()` accepts textual memory records from any adapter that can confirm a native write. When you add an adapter, verify the backend's commit receipt, native identity, and available fields.

For the registered isolated-writer preview, `record_write()` also accepts `NativeWrite` evidence. Pass the registered scope and lifecycle, the position from the completed native receipt, and the operation ID. Include `previous` only when the native update's original read identifies the exact captured predecessor in that writer's scope. The SDK queues the evidence, and the Journal decides whether the reference resolves. [Scope setup and evidence fields](../../docs/journal-contract.md#register-an-isolated-native-write-scope)

## Record a recall and its use

Create a `TaskCapture` at task entry with the Execution Hook collector. Call `record_start()` once with the authorized input text. Pass `None` when capture policy excludes the text. The SDK omits the full text if it exceeds 4 KiB in UTF-8. After the native search returns, pass the already materialized result to the Backend Adapter collector with the task's session and run ID. Supply a plain list or tuple of `RecallHit` entries with the native ID, captured text, and original mutation event ID when known. `record_recall()` preserves order, duplicate hits, and empty results. The SDK leaves lazy results unconsumed and records a capture gap for unsupported input.

```python
from memscope import TaskCapture

task = TaskCapture(execution, session_id)
task.record_start(authorized_input)
# After the existing search returns
recall_id = backend.record_recall(
    query, hits, session_id=task.session_id, run_id=task.run_id
)
# At the model client boundary
task.record_context(submitted_fragment, origin=selected_slot)
# After the task returns
task.record_result("completed", model=model_name, output=task_output)
```

Call `record_result("failed")` or `record_result("cancelled")` when the task boundary observes that outcome. Preserve the original exception or cancellation, and pass model or output evidence only when already available and authorized. A missing terminal observation leaves the outcome unknown. [Journal contract](../../docs/journal-contract.md#observation-fields)

The SDK attaches longer task outputs, model context, and extraction text to the existing observation. It freezes the captured bytes at the operation boundary and submits ordered chunks on the same bounded delivery queue. The Journal can verify complete content across batches. When the source or delivery budget leaves a field partial, the observation still identifies the recorded boundary and its available evidence.

At each actual model request, pass the authorized submitted fragment and its explicitly mapped origin to `record_context()`. The SDK assigns a distinct invocation ID for each request on the same task. Delivery retries preserve that ID. Build `selected_slot` with the backend `source_id`, the `event_id` returned by `record_recall()`, the zero-based `position`, and the selected `native_id`. Pass `None` when the origin is unavailable. The SDK preserves the fragment if the origin is malformed. Record the actual output at the existing result boundary. The Journal verifies the link within the same registered Target, task, and session. [Reference task implementation](../../examples/reference-agent/run.py)

## Delivery coverage

Create each collector once inside the process that captures observations. If a launcher forks workers, call `connect()` inside each worker after the fork. Each collector assigns its producer identity and numbers observation attempts from zero within its current epoch. Concurrent calls share that sequence, which tracks capture attempts. When an adapter cannot capture an observation at an existing boundary, call `record_gap()` with the session and run IDs already available there. The background worker reports exact lost positions and separately reports positions whose acknowledgement could not be confirmed. Missing chunks are tracked through the owner's content manifest. Retries reuse the original bytes and identity, including during shutdown. Check the original event reference to establish whether a submission committed after its acknowledgement was lost. [Journal delivery checks](../../tests/integration/journal/cases/ingest/delivery.py)

Call `close()` when the application stops submitting observations. A `False` result means the worker could not confirm a full drain within the wait, a batch exhausted its delivery attempts, or pending gap reports exceeded the collector's bound. Keep any original Target result or exception.

For a finite workload, the process that owns a collector can use `finish()` after its producers stop. It closes the collector and returns a local report with the producer, its latest epoch, and the last allocated sequence in that epoch. A null sequence means the collector started but made no allocations. If the sequence rolled over, earlier epochs are flagged as omitted from the boundary. The counts cover all epochs of that collector and distinguish known losses, exhausted acknowledgement retries, and positions still unsettled at the deadline.

The drain can be `drained`, `incomplete`, or `timed_out`. A drained collector can report known losses if it delivered the corresponding gap reports. An unconfirmed acknowledgement can correspond to a committed Journal event. The report is a producer claim. Verify actual receipt ranges, required references, and content coverage in the Journal.

## Release integration requirements

Qualify each integration at its existing Backend Adapter and Execution Hook boundaries. The deployment registers source identity and authority. The adapter and hook report supported evidence capabilities from the actual qualified boundaries. Preserve native call counts, arguments, results, errors and lazy consumption. Use independently bounded asynchronous delivery and allow the Target to finish during ingestion or analysis failure.

The release contract requires source-local sequence coverage, stable original references, immutable resolution, actual repeated calls within one task, and explicit partial or unknown evidence. A native experiment requires separate authorization. A state check uses a registered observation manifest with an actual consistency boundary. The examples on this page use the working preview SDK API. [Capture architecture](../../docs/architecture.md#capture-evidence-during-existing-target-operations) · [Journal API preview](../../docs/journal-contract.md)

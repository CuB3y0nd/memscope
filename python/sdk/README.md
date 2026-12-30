# MemScope Python SDK

Instrument clients you already use and mark where your application handles a task. The SDK captures supported native activity, visible model requests, and actual terminal outcomes using bounded background delivery. [Observation design](../../docs/architecture.md#capture-evidence-during-existing-target-operations)

Install the local package with `uv add --editable PATH_TO_MEMSCOPE/python/sdk`. Replace `PATH_TO_MEMSCOPE` with the repository path.

## Connect the SDK

Set `MEMSCOPE_SDK_TOKEN` in the application's environment using the SDK token issued by the deployment. The SDK defaults to `http://127.0.0.1:5700`. Set `MEMSCOPE_URL` for a different origin. Use HTTPS for non-loopback connections. If your application already manages its configuration and secrets, pass `MemScope(url=origin, token=token)`. [Register capture sources](../../docs/journal-contract.md#register-capture-sources)

At startup the SDK makes one background request for its approved source grants and field policy. The Journal verifies the deployment token and returns only the allowed backend or execution grants. Workbench opens Setup after contact is confirmed. `sdk.status` reports `connecting`, `connected`, or `unavailable`. `sdk.issues` reports connection and attachment problems without credential values.

Keep rules, independent inputs, and approvals outside the application. Awaiting approval leaves the usual application calls usable. A finite workload that needs to start with capture active can call `sdk.wait_until_ready(timeout=2)` before serving its first request and verify its expected attachments. Check actual observation delivery separately in Workbench.

## Instrument an existing application

```python
from memscope import MemScope

sdk = MemScope()
memory = sdk.instrument(memory)
```

Here `memory` is the application's existing supported client. Pass the returned instance to the application that performs the calls. When attaching memory and model clients together, use `memory, model = sdk.instrument(memory, model)`. A qualified memory client binds to the deployment’s one registered backend. Reattachment of the same instance reuses the original attachment. Use distinct clients for memory extraction and application model requests when you need both kinds of evidence. If the backend is outside the grant, a shared client cannot establish whether a request came from the backend or the application.

For native Chat Completions, pass the application's existing `OpenAI` or
`AsyncOpenAI` instance to `sdk.instrument()`. When using OpenAI Agents SDK,
pass the observed async client to `OpenAIChatCompletionsModel` and place the
task scope around `Runner.run()`. Record function results in the real function
implementation. Use one observation path per model request. The SDK base
package installs without any model client or agent framework dependency.
[Benchmark Agent](../../examples/benchmark-agent/README.md)

## Observe a task

```python
@sdk.task(input=lambda question: question)
def answer(question: str) -> str:
    return application.answer(question)
```

Use the decorator around the existing authenticated task function. The Task Scope associates actual operations with that task and records its normal return, exception, or cancellation. Use explicit mappings for approved materialized fields such as the session and actual input when they are available. A manual Task Scope supports an existing non-function entry point and records termination once as the scope exits. Low-level context hooks belong at the actual model request boundary.

When the application uses a supplied business reference time, point to the values in the same materialized JSON input it receives. For example, this mapping records an instant and its separately supplied time zone:

```python
from memscope import BusinessTime

with sdk.task(
    input=request,
    business_time=BusinessTime.from_task_input(
        instant="/clock/asOf", timezone="/clock/zone"
    ),
) as task:
    task.record_result(application.handle(request))
```

Use `date="/reference_date"` when the application uses a calendar date. Each JSON Pointer names an actual input field. Pass a materialized JSON object or array and point to strings carrying the original date, instant, or time zone. Opaque text and numeric epoch values carry no reference time evidence in this interface. Missing values, disabled input capture, and partial input leave reference time unverified. The SDK leaves prompts, application clocks, and the backend's native timestamps alone.

When the application writes an original user message through Mem0’s inferred
add path, it can use `task.memory_source_name("/question")` as that
message’s optional native `name` when it has no other name. Treat the
returned value as opaque and supply it from the application. If Mem0 later
uses the named history row in extraction, MemScope can verify the original
input and its business time. The pinned Mem0 prompt renders role and content
from those rows.

If a supported context builder knows the origins of the exact list submitted to the model, it may attach the mapping with `sdk.context(messages, origins=origins)`. Each origin gives a `message_index`, a half-open Python Unicode character `span`, and original retrieval objects and hit indices in `sources`. This maps evidence without altering the message. The SDK records an origin only when it can verify the actual object and slot. Requests without verified origins remain independently observable under the approved policy. A task result remains a separate observation from any individual model response. [Benchmark Agent](../../docs/benchmark-agent.md)

Each recorded search has a source-local operation ID assigned at its actual
return. The Journal event ID identifies the immutable observation and its
ordered recall slots. Retrying delivery preserves both IDs. Application
integrations continue to use the actual recall object for context mapping.

The ordinary Mem0 attachment reports the actual hits even when the exact write is unknown. The [protected Runner profile](../../docs/runner-isolation.md#qualify-exact-recall-inside-a-protected-native-copy) also receives an approved revision scope at startup. It compares the completed upsert and the original scored result through Core without a new native read. Applications pass no revision credentials or write IDs. The requested model stays on its invocation when visible. A model name alone cannot identify a memory or attribute a fault.

## Protect replies

REPLAY enables optional protection through an owner-managed local socket.
A deployment that supplies this capability can pass its path to
`MemScope(protection_socket=path)`. The SDK subscribes in the background.
Use `with sdk.context(messages, origins=origins)` in both synchronous and
asynchronous application code. Open it after selecting memories and before
starting the framework or opening the session. The same mapping supplies
observation evidence and lets the SDK check the native versions locally.
The deployment binds an approved continuous source check to this socket.
Versions can enter protected context as soon as they have a satisfied
result and no current Finding.

```python
from memscope import MemScope, MemoryUsePaused
from myapp import build_context, memory, protection_socket, run_agent

sdk = MemScope(protection_socket=protection_socket)
memory = sdk.instrument(memory)


async def chat(question: str) -> str:
    try:
        with sdk.task(input=question) as task:
            messages, origins = build_context(memory, question)
            with sdk.context(messages, origins=origins):
                reply = await run_agent(messages)
            task.record_result(reply)
            return reply
    except MemoryUsePaused as pause:
        return str(pause)
```

`build_context` and `run_agent` are application functions. Each origin points
to the inserted span and its original recall object and slot. Call the
application's existing Agent Framework inside the protected context.

Catch `MemoryUsePaused` outside the SDK Task Scope. The exception text is a
plain user-facing explanation. Authorized diagnostic interfaces can use
its `result` to distinguish a waiting review, a matching Finding and
unavailable evidence. For tasks that must use memory, pass
`require_memory=True` to also pause when no memory is available. If the
task has independent input and uses recall only as an optional addition,
`sdk.reviewed_slots(result, positions)` selects passed slots from the
original return. Construct the final context from those slots and declare
the resulting spans. Protection covers the memory declared at this boundary.
Expose additional assembly boundaries if the framework makes further recalls.

## Qualify the attachment

Test actual adapter behavior on the pinned supported version and with the approved configuration. Verify original calls, arguments, results, exceptions, cancellation, and effects under ordinary use and delivery failures. Record gaps for unsupported fields and unavailable boundaries. Keep Source and Run IDs, transport retry, and queue controls inside SDK and deployment code.

An installed dependency version and an observed capability are separate facts. The Mem0 adapter qualifies the installed Mem0 and Qdrant Python client together and checks the registered backend version. The deployment qualifies its Qdrant server as part of the native controls. SDK attachment makes no version probe against that server. The OpenAI adapter qualifies the native Python client independently for text Chat Completions and Mem0 extraction. Streaming and unqualified request shapes retain native behavior and have limited capture coverage. Unsupported clients remain usable and attachment issues are visible through `sdk.issues`. Recheck the affected native boundaries before declaring support for an upgrade.

Producer sequences track capture attempts within one source and epoch. A delivery receipt proves a Journal commit. A lost acknowledgement leaves the original commit uncertain until an independent Journal read can verify it. Finite shutdown reports describe producer drain and claimed final allocation. They can coexist with known gaps and missing content. Verify the exact stream and approved execution scope before concluding coverage. [Journal coverage](../../docs/journal-contract.md#report-capture-coverage)

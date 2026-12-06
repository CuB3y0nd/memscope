# Mem0 capture boundaries

The capture experiment answers a practical question. When Mem0 returns an empty list or raises an error, can MemScope tell what happened to the memory? The experiment runs a fictional support task using Mem0 OSS 2.2.1, Ollama, and disposable Qdrant and SQLite stores.

| Operation | Observed evidence |
| --- | --- |
| Inferred add | The model responded, Qdrant completed a write with `wait=true`, and Mem0 returned the same new ID. SQLite history recorded the add. |
| Empty add | A greeting produced valid extraction JSON with zero records. A separate call deliberately limited to one generated token finished with `length` and had an empty message. Both returned zero records and made no observed vector write. The model reply distinguishes the two cases. |
| Recall and model request | The task supplied its principal at entry. Mem0 returned the native recall list. The assembler chose the first record, and the client request bytes contained the exact assembled fragment. The record ID and recall position link the fragment to its source. |
| Native update | Qdrant completed an upsert for the existing ID before Mem0 returned. A separate check read back the new text under that ID. |
| Delete with failed history write | Qdrant completed the deletion. A controlled SQLite history fault then caused Mem0 to raise. A separate check found the point absent, while SQLite preserved only the earlier add and update entries. |
| Full evidence queue | A real scoped search returned the same records after one native search call, with one observation dropped. Local tests also preserved the exact result and exception objects and confirmed that later mutations leave the queued snapshot intact. |

The public Mem0 return records the outcome of the call. For this pinned configuration, a Qdrant completion receipt supplies evidence for the vector operation, and SQLite history supplies separate evidence. A missing receipt or model response leaves the corresponding outcome unknown. Each prototype hook runs at a call that the task already makes. The read-back checks belong to the isolated experiment.

The principal is supplied by the disposable task fixture. A real authentication integration still needs verification. The context observation ends at the bytes handed to the local model client. The prototype uses a single-threaded local queue with an event-count limit.

Reproduce the run with the repository's Mem0 integration instructions and compare the output with the recorded observations. [Run instructions](../tests/integration/mem0/README.md#reproduce-the-capture-boundary-check) · [Capture observations](../tests/integration/mem0/capture-observations.json)

## Real observations in the Journal

The support example used Gemma 4 E4B and MiniLM to write and recall one Basic plan record. PostgreSQL 19.0 retained two events and one observed version. In Firefox, the onboarding write and the later support recall both linked to that version. Reproduce the run with the [support example](../examples/customer-support/README.md).

The Journal smoke test delivered a recall before its capture event and showed an unresolved slot until the capture arrived. Repeating an identical batch preserved the original positions. Reusing an event ID with different evidence rejected the whole batch. After a Pro version arrived, the earlier reference still returned Basic and its write event. The test also checked separate read and ingest credentials and lookup under the wrong source. [Journal smoke test](../tests/integration/journal/smoke.py)

When the Journal endpoint was unreachable, the real Target still wrote and recalled the Basic record. The launcher reported incomplete evidence after the task finished. The collector test forced the queue to fill, retried an event with identical bytes after a lost response, and observed a capture gap after delivery recovered. The queue is held in process memory.

This example covers one fixed source and a confirmed native write plus the actual recall. The capture experiment also measured native delete and SQLite history. Those observations still need Journal integration.

## Trace the model's support decision

The support example's optional trace records the selected text at the Ollama client's HTTP request boundary and links it to the exact recall slot. The recorded run used the Basic plan at slot zero. The structured decision returned `eligible=false` with `outside_plan`. A separate read of the Journal matched the fragment to the recall and original write by source, session, native ID, and observed version.

The decision and fragment are available in the local trace file. A Run Inspector over the Journal needs persisted context-use and outcome evidence, including cases where an observed fragment has unknown provenance. An independent entitlement check can then compare that evidence with the subscription effective at the time of the task. [Trace a support decision](../examples/customer-support/README.md#trace-a-support-decision)

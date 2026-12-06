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

The support example records the selected text at the Ollama client's HTTP request boundary and links it to the exact recall slot. It records the structured response separately. The measured run used the Basic plan at slot zero and returned `eligible=false` with `outside_plan`. In Firefox, the Run Inspector linked through the recall and version to the original write. The same checks passed with the demo's Qdrant container stopped.

Schema version 2 adds context and result events to the same Journal. The Timeline opts into the additional kinds. The original event feed and version lookups remain available for existing readers. An upgrade test retained the preexisting Basic version and its event across the migration.

The Journal smoke test resolved a recall that arrived after the context event. Claims with a different session, native ID, slot, or text stayed unverified. A duplicate recall slot with a missing version retained only its recall link. When the Journal was unreachable, the real model still returned its structured decision. The launcher reported incomplete delivery after the task finished.

The inspector reports missing request or result evidence separately. The recorded model decision establishes what the model returned. An independent entitlement check still needs the subscription effective at the time of the task. [Inspect a support run](../examples/customer-support/README.md#inspect-a-support-run)

The version page uses the same verified links as the Run Inspector to find recorded uses in reverse. In the Journal smoke test, a context event appeared under Basic only after the matching recall arrived. A later version with the same native ID and text had an empty use list. The query kept the 100 newest uses in Journal order and listed a retried event once. [Find where a version was used](../examples/customer-support/README.md#find-where-a-version-was-used)

The version page can continue at a fixed Journal position. The query checks the version, context, and recall against that position. Tests appended a new use and delivered a late recall between pages. Both became visible after refresh. The original continuation returned only the rest of its original history. The browser test followed six pages with 105 distinct uses in a disposable database. The review demo contains one real case.

The Timeline also preserves its initial Journal boundary between pages. The test delivered a memory version after the first page. A recall on the older page kept its unresolved slots through the original continuation, then linked those slots after refresh. Firefox walked 107 ordered events in six pages on a disposable database, recovered from a failed continuation, and showed the event inserted during the walk only after refresh. [Browse a fixed Timeline](../examples/customer-support/README.md#browse-a-fixed-timeline)

## Verify an offline rebuild

Run the rebuild check from the repository root using Docker Compose and the repository's Rust toolchain.

```sh
./tests/integration/journal/rebuild.sh
```

The command starts a disposable PostgreSQL instance on an assigned loopback port. It discards the version projection, relationship view, and two related indexes inside the test database. It then replays retained mutation events and reapplies the versioned view and index definitions. The test compares the original events, Journal position, versions, recall order, and verified uses after two rebuilds. It also checks that reopening the Journal rejects a continuation issued before maintenance.

The same procedure reproduced four events, one version, and one verified use in a copy of the real support run. The check covers the local Journal's append-only evidence and the derived state it currently builds.

## Check uncertain current state

The reference Target confirms writes without supplying a trusted native order or current baseline. The workbench displays **Unknown** separately from the exact historical version. The isolated test sent Basic and Pro in both arrival orders and verified both versions by ID. It also tested identical text from separate writes, a retry of the original event, and a version older than the most recent 100. Rebuilding the version projection preserved the current-state result. [Read current-state evidence](../examples/customer-support/README.md#read-current-state-evidence)

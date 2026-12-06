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

The principal is supplied by the disposable task fixture. A real authentication integration still needs verification. The context observation ends at the bytes handed to the local model client. The prototype uses a single-threaded local queue with an event-count limit. The next slice needs to carry the verified facts through the Journal and show gaps when delivery is unavailable.

Reproduce the run with the repository's Mem0 integration instructions and compare the output with the recorded observations. [Run instructions](../tests/integration/mem0/README.md#reproduce-the-capture-boundary-check) · [Capture observations](../tests/integration/mem0/capture-observations.json)

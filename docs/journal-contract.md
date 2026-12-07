# Local Journal contract

This reference covers the local development preview. The HTTP API uses `/v1` and each ingest batch declares `schema_version: 1`. When the initial database schema changes during development, recreate the disposable database and recapture the example. The database migration numbers identify changes to PostgreSQL. The first release freezes the public HTTP and event semantics. [Architecture](architecture.md) · [ADR 0004](adr/0004-share-core-across-transports.md)

At startup, the preview binds a fresh Journal database to the source in `MEMSCOPE_SOURCE_ID` or uses `local` if the variable is absent. The server retains the stored source on reopening and rejects a conflicting source configuration. The ingest credential can append, and the distinct read credential can query the Journal. The full design requires project, source, run, and content authorization and cross-source reference verification. [MVP roadmap](roadmap.md)

## Observation fields

An ingest receipt acknowledges a committed Journal record. The Target supplies the captured evidence, and the Journal verifies references against that evidence.

| Fields | Source and use |
| --- | --- |
| `schema_version`, `events` | The SDK declares version 1 and submits one to 32 observations per batch. The HTTP body is limited to 64 KiB. Validation and deduplication apply to the whole batch. |
| `event_id` | The producer’s stable, source-local event UUID. Retries reuse this ID and its normalized payload. A different payload for the same ID is a conflict. |
| `session_id` | The native session supplied by the Target, or `null` when absent. Context and result observations require it. Core checks session consistency for local task evidence. A verified business principal requires independent integration evidence. |
| `payload.kind` | The type of observed operation or capture gap. It determines validation and what the workbench can show. |

| Event kind | Payload fields and what they establish |
| --- | --- |
| `mutation` | `native_id` identifies the written record in its registered source. `text` is the confirmed write's captured text. Optional `native_times` holds the backend's reported `created_at` and `updated_at` when available. Core gives the capture an immutable version ID. A native revision, commit order, or verified baseline is needed separately to infer current state. |
| `retrieval` | `query` records the query used by the Target. `hits` preserves the observed return list, including duplicates, in native order and within the 20-hit limit. Every hit records `native_id` and `text`. The optional `mutation_event_id` is an explicit link supplied by the capture producer. Core verifies the write, native ID, and body in the registered source before it resolves the exact version. |
| `capture_gap` | `dropped` counts lost observations reported by the producer. A positive count confirms a known gap. Assess coverage at the capture boundary before interpreting an empty result. |
| `context_use` | `run_id` associates one captured client request with a local task. `fragment` contains the actual recorded memory text, or `null`. The optional `retrieval` contains `event_id`, a zero-based `position`, and `native_id` for the claimed recall slot. Core checks the event kind, source, session, slot, identity, and captured fragment. This establishes what the client submitted. |
| `task_result` | `run_id` associates the result with the same local task. `model` is the reported model identifier. `output` is the Target-owned JSON object recorded at the result boundary, up to 8 KiB when serialized. The workbench renders its fields as recorded evidence. A verified model configuration, original response bytes, task completion, and correctness require their own evidence. |

Read an event's `received_at` as the Journal server's receipt time. Read `native_times` from the exact version to find the backend timestamps captured for that write. Missing fields mean the available evidence cannot establish those times. Business effective time still requires independent evidence. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

The preview accepts one context event and one result event per local run. Future multi-source or multi-invocation integrations need additional identity and coverage evidence. Captured facts such as model output can be inputs to a registered independent check. Rule verdicts belong to Check Results. [Shared observations](../crates/memscope-protocol/src/observation.rs) · [Independent check design](architecture.md#diagnose-with-independent-evidence)

## Journal API

Every path in the table starts with `/v1`. Pass the read token as a bearer credential for queries and the ingest token for the append request. The health request is public on the local listener.

| Operation | Arguments and result |
| --- | --- |
| `GET /health` | `status` is `ok` with HTTP 200 when the Journal responds within one second, or `unavailable` with HTTP 503 otherwise. This tests PostgreSQL access. |
| `POST /events` | Accepts the observation batch. Each receipt contains `event_id` for the producer and the committed Journal `position`. Identical retries return the original positions. |
| `GET /events`, `GET /events/page` | List stored events in descending Journal order. `include_runs=true` includes context and result events. The array route returns up to 100 events, and the page route supports continuation. |
| `GET /events/{source_id}/{event_id}` | Resolves one captured event in the named source. Use `include_runs=true` for a context or result event. |
| `GET /memories`, `GET /memory-versions/{version_id}` | Browse up to 100 recent observed versions or retrieve one immutable historical version by its Journal-assigned ID. |
| `GET /memory-versions/{version_id}/head` | Resolves the native identity behind the selected version and reports what the Journal can establish about its current state. |
| `GET /runs/{source_id}/{run_id}` | Reads the available context and result evidence for a local run. |
| `GET /memory-versions/{version_id}/uses`, `GET /memory-versions/{version_id}/uses/page` | Lists contexts with verified links to that exact version in descending Journal order. The array route returns up to 100 uses, and the page route supports continuation. |

| Response | Fields and what they establish |
| --- | --- |
| Journal event | `source_id` scopes links. `position` orders committed evidence. `received_at` is the Journal’s UTC receipt time. `observation` contains the original event. `recall_versions` holds the resolved version ID or `null` for each original recall slot, or an empty list for other events. Optional `observed_version_id` links a write to the version it actually captured. |
| Observed version | `source_id` scopes the native identity and capture event. `version_id` is assigned by the Journal and retained across retries and index rebuilds. `native_id` identifies the Target record and `text` holds its historical content. `captured_by` is the original capture event ID, which the workbench uses with `source_id` to open the event. Optional `native_times` comes from that same event. |
| Current state | `status` is `unknown` with the currently captured evidence. `reason` is `no_verified_baseline` for one observed version and `unordered_writes` when multiple versions share a native identity and their order is unverified. A read failure has its own HTTP status. |
| Run | `source_id`, `run_id`, and `session_id` identify and relate local evidence. `context` and `result` are each `null` when their observation is absent. |
| Run context | `event_id` links to the request capture. `fragment` holds the recorded text or `null`. `retrieval` contains verified links when available. Its `event_id` and `position` locate the original return slot, and `version_id` is `null` until Core can also resolve the write. |
| Run result | `event_id` links to the result capture. `model` and `output` carry the fields observed by the Target. |
| Recorded use | `source_id`, `run_id`, and `session_id` locate the run. `context_event_id` links to the client request capture. `position` and `received_at` place that observation in the Journal. A verified use establishes inclusion in context. A behavioral effect needs independent evaluation. |
| Page | `events` or `uses` holds the requested rows. `through` is the inclusive Journal boundary used to resolve rows and their links. `next_cursor` is an opaque continuation or `null` at the end. |
| Error | `error` identifies a Core rejection. The HTTP status distinguishes unauthorized access, missing resources, invalid batches or pagination, conflicting evidence, and Journal failures. HTTP decoding and body-limit errors use the transport’s own responses. |

Positions and boundaries are decimal strings to preserve PostgreSQL integer precision in JavaScript. They order what the Journal knew. Native occurrence order and a business fact’s effective time need independent evidence. Pages accept `limit` from 1 to 100 with a default of 20. Pass `next_cursor` as `after` for the same resource, parameters, and listener session. Refresh to establish a new boundary, including after server restart. [HTTP transport](../crates/memscope-server/src/transport/http.rs) · [Journal integration tests](../tests/integration/journal/)

The Streamable HTTP MCP endpoint uses `/mcp` and requires the read credential. The `inspect_memory` tool takes only `version_id` and calls the same authorized Core query as the HTTP version detail. Its structured result carries the same observed version fields. [MCP transport](../crates/memscope-server/src/transport/mcp.rs)

## Offline inspection fixture

The `inspect-memory` command resolves a trusted local file without a service or credentials. Its resolved reference shape tests the design’s structured native keys. The local HTTP preview currently exposes a single-source native string ID.

| Fields | Source and use |
| --- | --- |
| Fixture `schema_version`, `versions`, `content_objects` | Selects fixture format 1 and provides immutable versions and their captured values. Each content object's `id` resolves a fixture-local `content_ref`. Its `value` is the stored JSON, which can be `null`. |
| Reference `key`, `version_id` | Selects one exact version for a memory key, even if the same fixture contains later evidence. |
| Memory key `source_id`, `native_key`, optional `generation` | Scopes the identity to its source and, when established, its native lifecycle. `generation` uses an unsigned 64-bit decimal string. |
| Native key `kind` and its fields | `id` carries one opaque `id`. `namespaced` carries an ordered `namespace` and a `key`. `composite` carries ordered `parts`. These shapes preserve the backend’s identity without concatenating segments. |
| Version `reference`, `content`, `captured_by` | Holds the complete reference, the observed content state, and the original event. The event reference carries `source_id` and `event_id` and must match the key’s source. |
| Content `status`, `content_ref` | `available` and `truncated` refer to a saved full value or fragment. `redacted` may refer to a safe copy. `not_captured` and `unavailable` explain the absence of a value. |
| Inspection `version`, optional `captured_content` | Returns the exact version and the referenced value if one is recorded. Omission signals content without a saved value. JSON `null` is a possible saved value. An unresolved required content reference or ambiguous selected version is an error. |

Use the fixture to test reference equality and failure paths. Use the live integration suite to verify registration, authorization, late links, and storage behavior. [Cross-language fixtures](../tests/contracts/) · [Offline executable tests](../crates/memscope-server/tests/inspect_memory.rs)

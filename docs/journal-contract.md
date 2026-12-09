# Local Journal contract

This reference covers the local development preview. The HTTP API uses `/v1` and each ingest batch declares `schema_version: 1`. Recreate the disposable database and recapture the example after changes to the initial schema or the stored event shape. The database migration numbers identify changes to PostgreSQL. The first release freezes the public HTTP and event semantics. [Architecture](architecture.md) · [ADR 0004](adr/0004-share-core-across-transports.md)

## Register capture sources

Each local Journal database serves one Target and one execution environment. The Journal and Python SDK read the deployment-owned `memscope-capture.json` in their working directory by default. For a custom path, pass `memscope serve --capture-config FILE` or `CaptureConfig.load(path)` at the corresponding entry point. The reference launcher generates the private file and mounts it read-only into the Target. The Journal binds the two identities on first start and checks them again on reopening. [Reference launcher](../examples/reference-agent/demo.sh)

| Capture file field | Purpose |
| --- | --- |
| `journal_url` | Origin the SDK's background workers use to submit evidence. |
| `backend.id`, `backend.ingest_token` | Stable Backend Adapter identity and grant for native operations, mutations, retrievals, and capture gaps. |
| `execution.id`, `execution.ingest_token` | Stable Execution Hook identity and grant for task starts, model context, outcomes, and capture gaps. |
| `backend_profile` | Optional deployment-qualified adapter name, version, credential-free configuration, and observation boundaries. |
| `execution_authentication` | Optional grant for the registered Execution Hook to submit actual task authentication from one approved `issuer` and `method`. Omit it for ordinary file replay. |

Keep the capture file readable only by processes that need its ingest credentials. Set `MEMSCOPE_READ_TOKEN` separately on the Journal for investigation. Keep storage credentials, read access, and native write authority outside the capture file.

### Choose deployment settings

The benchmark launcher provisions the temporary database and credentials and uses loopback defaults. Use these settings when deploying the Journal directly or changing a benchmark runtime.

| Where | Settings |
| --- | --- |
| Journal startup | `memscope serve` listens on `127.0.0.1:5700` and serves `web/dist`. Use `--listen` and `--web-dir` for different local values. |
| Journal credentials | Supply `DATABASE_URL` and `MEMSCOPE_READ_TOKEN` from the deployment's secret configuration. The benchmark launcher supplies these automatically. |
| Reference replay overrides | The optional root `.env` selects the Workbench, PostgreSQL, and Qdrant ports and the local Ollama URL. The launcher passes the discovered native endpoints and the capture file to the Target. |

[Reference replay instructions](../examples/reference-agent/README.md#run-a-case)

Use distinct source identities of 1 to 128 ASCII letters, digits, hyphens, or underscores. Supply distinct bearer credentials with at least 24 printable non-space ASCII characters. Core assigns the reporting source from the ingest credential and rejects a batch if any event falls outside that grant. The local read credential covers both sources in its database. Project-level, per-run, and content grants belong to the broader authorization design. [MVP roadmap](roadmap.md)

The reference deployment supplies the Mem0 profile automatically. The reference adapter matches it to the installed release and materialized storage and provider configuration without calling Mem0. It reports the matched observation boundaries in the local trace. `GET /v1/sources` and the MCP `list_sources` tool show the authorized deployment registration without credentials. They describe the approved configuration. Use recorded events and resolved references to establish the evidence available for a particular task. A profile describes observation of existing calls. Side-effect-free native reads, active execution, and repair require their own qualification. [Source grants](../crates/memscope-core/src/sources.rs) · [Capability model](architecture.md#capture-evidence-during-existing-target-operations)

### Register a task authentication boundary

When your Target provides an authenticated task entry, qualify that boundary with a positive and a missing-evidence control. Set `execution_authentication` in the deployment capture file before the Journal's first start. Its `issuer` is the identity authority and its `method` names the mechanism the Target actually uses. Each value is 1 to 128 printable, non-space ASCII characters. Reuse the same registration on restart. To try a different authority during development, start a fresh Journal.

Core accepts this evidence only on `task_started` from that Execution Hook, with an exact issuer and method match. The registration appears in the existing source queries under the Journal read grant. The grant lets the Hook report evidence and requires the deployment to keep its ingest credential with the trusted producer. Journal read access, Target resource access, and native writes have separate authorization. [SDK example](reference-agent.md#record-task-authentication)

### Register an isolated native write scope

For an isolated writer that has passed qualification, prepare its registration before the dedicated Journal's first start. Substitute the actual native scope for `COLLECTION`.

```sh
memscope native-write-scope prepare COLLECTION
memscope serve --native-write-registration memscope-native-write.json
```

The prepare command generates the lifecycle ID and creates a new `memscope-native-write.json`. It rejects an existing file. The deployment must enforce one writer, bind the credential to that writer, and qualify its completed native positions. Keep the registration with the Journal and pass its scope and lifecycle to the qualified adapter through trusted deployment configuration. Reuse the same registration when restarting that Journal. If the native scope is recreated, prepare a fresh registration and use a fresh Journal. Ordinary observation starts with `memscope serve`.

A confirmed mutation from this scope can carry `native_write` with `native_scope`, `scope_lifecycle`, and the completed `position` as a canonical unsigned decimal string. Use an actual `operation_id` and session. For a directly identified update, `previous` contains the predecessor's source-local `event_id`, its native `position`, and the exact `text` returned by the native operation's existing pre-state read. The adapter must have evidence that the referenced write supplied that pre-state. If a missed write, deletion, or reused identity makes continuity uncertain, omit `previous`. The exact historical query resolves the claim when both writes are available. Core requires the same source, native record, scope and lifecycle, matching before text and position, and no observed intermediate native write. A mismatch or unavailable reference leaves the write readable with its relationship unresolved. [Native validation controls](mem0-capture.md#verify-a-direct-version-transition)

## Import a verified snapshot record

Use the local administrative command with `DATABASE_URL` set to an initialized Journal database on an IP loopback address or Unix socket. This command requires database access. The HTTP ingest grants permit live observations, and the snapshot import uses the local administrative path.

```sh
memscope snapshot import --manifest MANIFEST_JSON --artifact-dir ARTIFACT_DIRECTORY
```

Prepare the manifest from the adapter's approved and verified native readback while the isolated Target is quiescent. It declares `schema_version` 1, the registered Backend Adapter `source_id`, an immutable `event_id`, and one observed `native_id` and `text`. The `snapshot` records the backend-defined `native_scope`, its verified `scope_lifecycle` UUID, and the actual `captured_at` time. Its `through` field is the decimal Journal position at the capture boundary. `through_event` identifies the exact event at that position, or is `null` at position zero.

The `artifacts` list contains the files the qualified preparation workflow used, with each file's `name`, decimal `byte_length`, and lowercase `sha256`. The command verifies each file and binds the manifest to the registered source and Journal boundary before writing the observation. The authorized operator establishes native consistency and the record's scope. The imported record receives its own immutable observed version. Other records keep their existing evidence and uncertainty. [Adapter capabilities](architecture.md#capture-evidence-during-existing-target-operations) · [Snapshot observation fixture](../tests/contracts/snapshot-observations.json)

For the reference Mem0 stack, the bundle pairs a Qdrant collection snapshot with a SQLite backup captured at the same quiescent boundary. The former preserves the native vector store and point payloads. The latter preserves Mem0 history and recent messages. The files stay in the artifact directory. The Journal stores the approved readback for one record, its scope and capture boundary, and the file identities needed to trace that readback. [Native snapshot control](mem0-capture.md#verify-a-paired-native-snapshot)

## Observation fields

An ingest receipt acknowledges a committed Journal record. The Target supplies the captured evidence, and the Journal verifies references against that evidence.

| Fields | Source and use |
| --- | --- |
| `schema_version`, `events`, `contents` | The SDK declares version 1 and submits up to 32 observations per batch. Optional `contents` declares attached fields with the events that own them. A later content-only batch has an empty `events` array and carries chunks. The HTTP body limit is 64 KiB per batch. |
| `event_id` | The producer’s stable, source-local event UUID. Retries reuse this ID and its normalized payload. A different payload for the same ID is a conflict. |
| `session_id` | The native session supplied by the Target, or `null` when absent. Task start, context, and result observations require it. Core checks session consistency for local task evidence. |
| `authentication` | Optional task-start envelope evidence. `principal.issuer` scopes the identity, `principal.subject` contains the subject identifier established by the Target, and `method` records how the Target authenticated it. Subject identifiers can use up to 128 UTF-8 bytes and must exclude control characters. The task-start event itself is the immutable authentication evidence reference. |
| `operation_id` | A source-local UUID assigned to one native operation. Extraction events require it and a session. A confirmed write can carry the same ID when the adapter observes that association. |
| `payload.kind` | The type of observed operation or capture gap. It determines validation and what the workbench can show. |

| Event kind | Payload fields and what they establish |
| --- | --- |
| `operation` | `name` is `extract` and `status` is `returned`, `failed`, or `cancelled`. `inputs` provides the observed `new_messages`, `recent_messages`, and `existing_memories`. `output` is the observed extraction response. A return alone establishes no confirmed commit. |
| `mutation` | `native_id` identifies the affected record in its registered source. A write carries its captured `text` and optional `native_times`. Core assigns it an immutable version ID. A confirmed deletion carries `change: "delete"` and omits both text and timestamps. It creates an event for the native identity and leaves the authorized historical versions available. |
| `state_observed` | A locally imported positive observation carries the actual `native_id`, `text`, and verified `snapshot` boundary. It establishes a historical state within the stated scope. |
| `retrieval` | `query` records the native search input. Provide `run_id` and `session_id` when the task entry propagated the association. `hits` preserves up to 20 entries in native order, including duplicates. Every hit carries `native_id` and `text`. The optional `mutation_event_id` points to a confirmed write in the reporting Backend Adapter source. Core verifies its native ID and text before resolving the exact version. |
| `capture_gap` | `dropped` counts observations the producer could not capture or whose delivery it could not confirm within its retry budget. The envelope's `session_id` scopes the gap to a known session. A null session leaves the gap at source level. A lost acknowledgement can leave the original observation in the Journal. |
| `task_started` | `run_id` identifies the task at its entry boundary. `input` holds authorized text with a capture status and a 4 KiB UTF-8 limit. The reference Target submits the prepared question. The SDK omits the entire text when it exceeds the limit. |
| `context_use` | `run_id` associates a captured client request with the task. `fragment` contains the actual recorded memory text, or `null`. The optional `retrieval` identifies the claimed slot by backend `source_id`, `event_id`, zero-based `position`, and `native_id`. Core checks the registered source, event kind, run, session, slot, native ID, and fragment. An unresolved origin preserves the original observation and produces no verified use. |
| `task_result` | `run_id` associates observed task termination with the same local task. `outcome` is `completed` for a normal return, `failed` for an observed error, or `cancelled` for observed cancellation. `model` and `output` are nullable. The Target-owned JSON output can be sent inline up to 8 KiB or attached to the result event. Correctness requires an independent check. |

Read an event's `received_at` as the Journal server's receipt time. Read `native_times` from the exact version to find the backend timestamps captured for that write. Missing fields mean the available evidence cannot establish those times. Business effective time still requires independent evidence. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

Extraction inputs and output each carry a `status`. `available` and `truncated` carry captured `text` up to 4 KiB in UTF-8. An empty available value is valid evidence. `not_captured` records an omission by the source, and `unavailable` records an evidence gap. The reference adapter captures the selected fragments by default. It leaves system instructions, request headers, and hidden reasoning outside this observation. Supply only fields permitted by the source's data scope.

### Attach longer evidence

Use attached content for task output, submitted model context, and the three extraction input fields and response. The event retains its observed boundary, and its manifest identifies the event and exact field. The manifest carries the captured byte length as a decimal string, chunk count, and SHA-256 digest. Its `complete` flag is false if the source observed only a prefix.

Send indexed UTF-8 chunks of at most 8 KiB each. A content object can span batches. Retries reuse identical manifests and indexed bytes. The Journal reports `available` after verifying the complete content. It reports `partial` when chunks are missing or the source observed only a prefix. Available chunks remain readable with the event's grant. Queue pressure can leave incomplete evidence while the Target continues operating.

An event list flags attached content with `has_content`. Event details and Run context and result responses expose `contents` summaries. Each summary carries the field, status, declared byte and chunk counts, and received chunk count. An inline placeholder for an attached field is interpreted together with its summary. Read individual chunks by the parent source, event, field, and index. The Workbench loads them after expansion.

The preview accepts one start, one context, and one result event per local run. The start can arrive with or after other run evidence. An absent start leaves the task entry unobserved. An absent result leaves the outcome unknown, including when a process exits before capture or delivery. An absent authentication field leaves the caller unknown. Historical configuration requires separate evidence. A link can resolve after the Backend Adapter delivers a delayed recall or write. Captured facts such as model output can be inputs to a registered independent check. Rule verdicts belong to Check Results. [Shared observations](../crates/memscope-protocol/src/observation.rs) · [Independent check design](architecture.md#diagnose-with-independent-evidence)

## Journal API

Every path in the table starts with `/v1`. Pass the read token as a bearer credential for queries and the reporting source's ingest token for the append request. The health request is public on the local listener.

| Operation | Arguments and result |
| --- | --- |
| `GET /health` | `status` is `ok` with HTTP 200 when the Journal responds within one second, or `unavailable` with HTTP 503 otherwise. This tests PostgreSQL access. |
| `POST /events` | Accepts the observation batch. Each receipt contains `event_id` for the producer and the committed Journal `position`. Identical retries return the original positions. |
| `GET /events`, `GET /events/page` | List stored events in descending Journal order. `include_runs=true` includes task start, context, and result events. The array route returns up to 100 events, and the page route supports continuation. |
| `GET /events/{source_id}/{event_id}` | Resolves one captured event in the named source. Use `include_runs=true` for a task start, context, or result event. |
| `GET /events/{source_id}/{event_id}/content/{field}/{index}` | Reads one authorized chunk from the named parent event and field. A missing chunk returns 404. |
| `GET /events/{source_id}/{event_id}/sources` | Follows the verified evidence behind a recorded model request in the registered Execution Hook source. A wrong source or event kind returns 404. |
| `GET /memories`, `GET /memory-versions/{version_id}` | Browse up to 100 recent observed versions or retrieve one immutable historical version by its Journal-assigned ID. |
| `POST /memories/search` | Searches retained versions with a JSON body containing a `query` string of 1 to 128 Unicode scalar values. Returns up to 100 matches in descending Journal receipt order. Invalid input returns `invalid_search_query`. A database deadline returns `search_timeout` (503). |
| `POST /memories/search/similar` | Accepts the same query body and uses the same read grant. Returns up to 100 versions ranked by word similarity, with newer Journal positions first when scores tie. Uses the same invalid-input and deadline responses. |
| `GET /memory-versions/{version_id}/head` | Resolves the native identity behind the selected version and reports what the Journal can establish about its current state. |
| `GET /runs/{source_id}/{run_id}` | Reads the available entry, native recall, context, and result evidence for a run in the named Execution Hook source. |
| `GET /sources` | Lists the registered source IDs and optional deployment-qualified observation profile. |
| `GET /memory-versions/{version_id}/uses`, `GET /memory-versions/{version_id}/uses/page` | Lists contexts with verified links to that exact version in descending Journal order. The array route returns up to 100 uses, and the page route supports continuation. |

| Response | Fields and what they establish |
| --- | --- |
| Journal event | `source_id` scopes links. `position` orders committed evidence. `received_at` is the Journal’s UTC receipt time. `observation` contains the original event. `recall_versions` holds the resolved version ID or `null` for each original recall slot, or an empty list for other events. Optional `observed_version_id` links a write or state observation to the version it captured. |
| Observed version | `source_id` scopes the native identity and capture event. `version_id` is assigned by the Journal and retained across retries and index rebuilds. `native_id` identifies the Target record and `text` holds its historical content. `captured_by` is the original capture event ID, which the workbench uses with `source_id` to open the event. Optional `native_times` comes from that same event. |
| Memory search | `versions` contains up to 100 immutable observed versions. `truncated` is true when more versions matched. A match describes how the query compares with retained text. Task relevance and current state require their own evidence. |
| Version transition | On exact version reads, `previous_version_id` links the directly preceding historical version if the Journal verified the scoped native evidence. This relationship describes that update only. The current-state query has separate evidence requirements. |
| Operation detail | `operation_writes` contains the first 20 confirmed writes and whether the list reached its limit. A write detail can include `operation_event_id`. Both links require the same registered source, native session, and operation ID. Late observations become visible on a fresh detail read. These links describe an observed operation and its confirmed writes. They establish no per-input semantic derivation. |
| Deletion history | `deletion_history.versions` contains the retained `version_id` and `text` pairs from matching writes for the deletion's source and native ID. It is empty when no matching write is available within the read boundary. Event lists include one preview and event details include up to 20 versions in reverse Journal order. `truncated` indicates that more matching versions exist within the boundary. The order of the record's native operations remains unverified. |
| Current state | `known_at_snapshot` links the verified evidence and its capture time. Later evidence that may affect the record yields `unknown` with `unverified_after_snapshot` and preserves the snapshot reference. For observed writes, the reasons are `no_verified_baseline` or `unordered_writes`. Where available, `deletion` links to recorded deletion evidence for the write's source and native ID. A read failure has its own HTTP status. |
| Run | `source_id`, `run_id`, and `session_id` identify and relate local evidence. `start`, `context`, and `result` are each `null` when their observation is absent. |
| Run recalls | `recalls.searches` lists up to five native searches from the registered Backend Adapter for the same run and session. The list is newest first by Journal receipt. Each search carries the original source and event IDs, the captured query, and up to 20 hits in the original native order, including duplicates. Each hit carries its native ID and captured text. Its `version_id` is `null` when the original write cannot be verified. An empty search list indicates missing recall evidence. A recorded search with no hits shows an observed empty response. `recalls.truncated` indicates older matching searches in the Journal. |
| Run start | `event_id` links to the task entry capture. `input` carries the recorded text or its capture status. When present, `authentication` shows the principal and method recorded at that same boundary. |
| Run context | `event_id` links to the request capture in the Execution Hook source. `fragment` holds the recorded text or `null`. When available, `retrieval` gives the Backend Adapter `source_id`, `event_id`, and original slot `position`. `version_id` is `null` until Core can also resolve the write. |
| Run result | `event_id` links to the terminal observation. `outcome` carries the observed task termination. `model` and `output` are `null` when their evidence is unavailable. |
| Recorded use | `source_id`, `run_id`, and `session_id` locate the run. `context_event_id` links to the client request capture. `position` and `received_at` place that observation in the Journal. A verified use establishes inclusion in context. A behavioral effect needs independent evaluation. |
| Page | `events` or `uses` holds the requested rows. `through` is the inclusive Journal boundary used to resolve rows and their links. `next_cursor` is an opaque continuation or `null` at the end. |
| Error | `error` identifies a Core rejection. The HTTP status distinguishes unauthorized access, missing resources, invalid batches or pagination, conflicting evidence, and Journal failures. HTTP decoding and body-limit errors use the transport’s own responses. |

Positions and boundaries are decimal strings to preserve PostgreSQL integer precision in JavaScript. They order what the Journal knew. Native occurrence order and a business fact’s effective time need independent evidence. Pages accept `limit` from 1 to 100 with a default of 20. Pass `next_cursor` as `after` for the same resource, parameters, and listener session. Refresh to establish a new boundary, including after server restart. [HTTP transport](../crates/memscope-server/src/transport/http.rs) · [Journal integration tests](../tests/integration/journal/)

In Workbench, choose **Search** to match a Unicode case-folded substring. Spaces and punctuation keep their literal meaning. If a successful literal search finds nothing and the query contains at least three consecutive letters, Workbench also looks for similar text. Numeric-only queries stay literal. PostgreSQL compares adjacent words through strict word similarity with a threshold of 0.5. Workbench identifies similar results and highlights corresponding words in the original text as a reading aid. The highlights can differ from the full passage PostgreSQL used to rank the result. Over MCP, use `search_memories` and `find_similar_memories` for the same Core queries.

Both searches read only retained versions from the registered backend source. Each result links to the immutable version and its original capture. A completed empty result covers the retained text within that source and the selected matching method. Capture gaps and retention can leave other Target evidence unavailable. The same trigram index supports both operations, with a 750 ms search statement deadline. [PostgreSQL trigram indexes](https://www.postgresql.org/docs/19/pgtrgm.html)

The Streamable HTTP MCP endpoint uses `/mcp` and requires the read credential. The read tools call the same authorized Core queries as HTTP. `read_content` takes `source_id`, `event_id`, `field`, and `index`. `trace_memory_sources` takes the source and event IDs of a recorded model request. [MCP transport](../crates/memscope-server/src/transport/mcp.rs)

### Trace submitted memory

Open **Trace submitted memory** from a model context event or the model context section of the Run Inspector. In Timeline, each event title opens that exact observation. **View run** opens the wider task from an execution event. **Sent to the model** opens the recorded context from its verified recall position.

The trace starts with that exact `context` event. When the Journal verifies a recall link, `recall` identifies the original event and its zero-based slot. A verified version includes its immutable text and reported `native_times`. `write` identifies the capture of that version. `extraction` identifies the operation linked to that write in the same backend source and session.

Each event carries its Journal receipt time in UTC. `native_times` describes the backend's reported creation and modification times for the version. The trace preserves unknown native times and does not infer business effective dates from text. The extraction link reaches the observed operation. It supports inspection of the actual request and response at that boundary. A per-turn derivation requires its own evidence.

`stop` identifies the first unverified recall link, original version, or extraction association. Each unavailable step remains `null`. A `null` stop means the trace reached the captured extraction, which is the scope of this query. The query reads only from the Journal and uses the local read grant. [Evidence and independent diagnosis](architecture.md#diagnose-with-independent-evidence)

The MCP text presentation lists the same verified links from source to model input. It describes the extraction and write as observations of the same operation, and identifies the exact historical version, original recall position, and submitted fragment. The list follows evidence relationships even when observations arrive out of order. Labels identify only the relationships available in that tool result. Journal receipt times and backend record times keep their original meanings in the structured response. Independent evidence is required to assess the task outcome. [MCP tool results](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#structured-content)

Use `inspect_run` with the registered Execution Hook `source_id` and its `run_id`. It calls the same authorized Core query as `GET /v1/runs/{source_id}/{run_id}`. The structured result preserves the observed start, bounded ordered recall, actual context links, and task outcome. Missing observations remain null. Unknown Runs and mismatched sources return the same `not_found` tool error. [Run query](../crates/memscope-core/src/runs.rs) · [HTTP and MCP verification](../tests/integration/journal/cases/queries/mcp.py)

## Offline inspection fixture

The `memscope memory inspect` command resolves a trusted local fixture without a service or credentials. Its resolved reference shape tests the design’s structured native keys. The local HTTP preview exposes textual native IDs in the Backend Adapter source.

| Fields | Source and use |
| --- | --- |
| Fixture `schema_version`, `versions`, `content_objects` | Selects fixture format 1 and provides immutable versions and their captured values. Each content object's `id` resolves a fixture-local `content_ref`. Its `value` is the stored JSON, which can be `null`. |
| Reference `key`, `version_id` | Selects one exact version for a memory key, even if the same fixture contains later evidence. |
| Memory key `source_id`, `native_key`, optional `generation` | Scopes the identity to its source and, when established, its native lifecycle. `generation` uses an unsigned 64-bit decimal string. |
| Native key `kind` and its fields | `id` carries one opaque `id`. `namespaced` carries an ordered `namespace` and a `key`. `composite` carries ordered `parts`. These shapes preserve the backend’s identity without concatenating segments. |
| Version `reference`, `content`, `captured_by` | Holds the complete reference, the observed content state, and the original event. The event reference carries `source_id` and `event_id` and must match the key’s source. |
| Content `status`, `content_ref` | `available` and `truncated` refer to a saved full value or fragment. `redacted` may refer to a safe copy. `not_captured` and `unavailable` explain the absence of a value. |
| Inspection `version`, optional `captured_content` | Returns the exact version and the referenced value if one is recorded. Omission signals content without a saved value. JSON `null` is a possible saved value. An unresolved required content reference or ambiguous selected version is an error. |

Use the offline sample to test reference equality and failure paths. Use the live integration suite to verify registration, authorization, late links, and storage behavior. [Offline sample](../crates/memscope-server/tests/fixtures/historical-memory.json) · [Offline executable tests](../crates/memscope-server/tests/inspect_memory.rs) · [Cross-language observation fixtures](../tests/contracts/)

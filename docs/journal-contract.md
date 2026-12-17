# Local Journal API preview

Use this reference to run and inspect the development build. Its HTTP API uses `/v1` and each ingest batch declares `schema_version: 1`. After an incompatible development change, start a fresh disposable database and replay its trusted observations. Preserve retained evidence separately with its matching code revision. [Shared contract ADR](adr/0004-share-core-across-transports.md)

Replay disposable datasets captured with a business-time `basis` that has no
`fields` mapping. The original events need exact input field positions under
the current development contract. [Business time ADR](adr/0007-verify-business-time-against-captured-input.md)

## Release contract acceptance

The release contract defines `Operation`, `StateObserved`, `Mutation`, `Retrieval`, `RecallState`, `TaskStarted`, `ContextUse`, `TaskResult`, and `ConfigurationChanged` as observation variants. Each authorized stream can report bounded coverage gaps in its ingest batch using a source, producer, epoch, and sequence range. A published check states its evaluated event, task or snapshot boundary, coverage, and independently approved specification. Late evidence can revise the check while preserving the earlier result and what was known at that time.

The release also requires exact content and evidence references within their own authorization scopes, recorded multiple calls per task, and shared authorized Core methods for HTTP, Web and the 13 MCP tools. The browser reloads durable resources after an update notification. The preview details in the rest of this page apply only to the current implementation. [Journal design](architecture.md#journal-and-historical-queries) · [Independent checks](memspec.md) · [Roadmap](roadmap.md)

## Prepare and run a check

One local Workbench operator can manage public rules, run checks, and explicitly approve suitable independent reference material. These routes accept the active Workbench session or its `MEMSCOPE_READ_TOKEN` as a bearer for trusted local clients. Browser POSTs require the matching Origin and session CSRF token. Core checks the exact rule revision, observation, and authorized evidence on each request.

| Operation | Contract |
| --- | --- |
| `GET /v1/checks/approvals` | List visible, active approved rules and their registered source, event type and parameter. |
| `GET /v1/checks/templates` | Show starting questions and their supported evidence profile. |
| `POST /v1/checks/approvals` | Approve check settings. Send the profile, question, registered source, trigger, request ID and exact approval to replace, when editing. |
| `POST /v1/checks/prepare` | Send `rule` and `subject`. Read the current applicable reference, binding availability, coverage and registered status. The operation is read-only. |
| `POST /v1/checks` | Send `rule`, `subject`, `expected_input` and `request_id`. To approve input for the check, add `reference` and `confirm_applicability: true`. Add `replace_existing: true` to correct an existing reference. Core derives the cut and registers work atomically. |
| `POST /v1/checks/inputs` | Freeze the declared text array under an independently approved source and actual scope. Describe a planned slot or an explicit known-subject binding. The owner entry point accepts Benchmark provenance for held evaluation. A private benchmark task plan can include `task_input` in its Planned placement. |
| `GET /v1/checks/{check_id}` | Read one immutable, authorized result. The response fixes the approved rule, original event, bound input revision, committed position, requirements, evidence gaps and outcome. Pending or hidden results appear unavailable. The same result is available through authorized MCP inspection. |

### Check whether a write preserves its source

In Workbench, open **Rules → New check**, choose a preset, and either keep
or edit its question. Select whether to check a recording manually or
automatically admit new writes from the registered Backend Adapter. The
Journal owner can send those same settings through the CLI.

```sh
memscope check approve SETTINGS.json
```

The settings include an operator-facing `name`, a `source_id`, the
`source_fidelity` evidence `preset`, a `question` of kind `preset` or
`custom` with its `text`, a `mode` of `selected` or `continuous`, a
UUID `request_id`, and `replaces` with the exact revision or null. Continuous
registration considers writes after approval and records reviewable work
without launching a model.

Select an actual committed write in Workbench or submit its exact reference
with `memscope check run FILE`. Core resolves the written version and its
complete, verified extraction inputs. Missing or ambiguous provenance returns
an inconclusive result. A qualified text question waits for an independent
decision. Use `memscope check pending --job-id ID` to read its frozen inputs
and `memscope check verify FILE --job-id ID` to record the review. Retrying
with unchanged evidence recovers the same attempt. Newly available evidence
can produce a new result while preserving the earlier decision.

A public violation can include a reviewed reason and exact source and write
excerpts. Core verifies the excerpts before publishing them through the
existing Finding. The Journal owner can set `private: true` in the settings
to keep the result owner-only.

Rules and input references carry `id` and the exact decimal `revision`. Send a null `expected_input` when preparation found no binding. For a combined approval and check, `reference.kind` is `New` with a `texts` array and source, or `Reuse` with the approved data reference. Source kinds are `Attestation`, `ExistingContent`, and `Excerpt`. Each text slot preserves its original string and whitespace. The binding's source policy controls accepted provenance. One fully approved operation registers the revision and its result or pending job. The returned registration includes its stable logical identity and any current Check or Job IDs.

Keep the same request ID and body to recover an uncertain submission. Current permissions are checked first. A changed binding or reuse of a request ID with different data returns a conflict. An earlier completed check retains its old input. The local preview supports one Target, Selected checks and a manually verified semantic job. [CLI and evaluation](memspec.md#run-a-selected-check)

The independent owner can explicitly reuse one prepared task reference after Core matches the exact session and complete structured input fixed in the plan. The start and terminal event must come from the same registered source, run, session and producer epoch. The producer sequence must place the start before termination. An ambiguous session, malformed input or earlier evidence cannot qualify. This development replay provisions a fresh source and one new session before sending the prepared task. Core remembers the verified start and keeps the reference attached to that attempt. [Benchmark task check](../benchmarks/README.md#prepare-independent-reference-and-review-a-check)

## Register capture sources

Each local Journal database serves one Target and one execution environment. Start the server with the private registration using `memscope serve --capture-config FILE`. In that file, `sdk.token` is an independently generated SDK token. Set `sdk.sources` to `backend`, `execution`, or `both`. Backend enrollment requires a qualified `backend_profile`. The separate `execution_capture` flags `input`, `output`, and `request` default to false and control task/tool input, task/tool output, and model request/response content respectively. The Journal enforces these limits for inline content and attachments. The deployment gives the application only its SDK token and Journal origin. [SDK setup](../python/sdk/README.md#connect-the-sdk) · [Reference launcher](../examples/benchmark-agent/demo.sh)

| Source | Allowed evidence |
| --- | --- |
| Backend Adapter | Confirmed native mutations, retrieval, extraction operations, and backend capture gaps. The deployment can also register a qualified profile and an independently verified writer scope. |
| Execution Hook | Task entry and terminal outcome, individual model requests and responses, tool operations, and execution capture gaps. A separately registered authority can provide task authentication evidence. |

Set `MEMSCOPE_READ_TOKEN` on the Journal for the Workbench operator. Keep it, storage credentials, and native write authority outside the SDK environment.

`POST /v1/sdk/connect` accepts the deployment's SDK bearer and an empty request. The response includes nullable `backend` and `execution` grants. Each included grant has a `source` with an ID and its own write-only credential. Backend grants carry the qualified adapter and version. Execution grants carry the approved capture flags. The response is private and sent with `Cache-Control: no-store`. The SDK token authorizes only this exchange. Source write grants authorize only their own ingest.

The exchange confirms contact without adding observations or advancing the Journal cursor. `GET /v1/settings` exposes connection confirmation to the operator separately from capture evidence.

### Choose deployment settings

The benchmark launcher provisions the temporary database and credentials and uses loopback defaults. Use these settings when deploying the Journal directly or changing a benchmark runtime.

| Where | Settings |
| --- | --- |
| Journal startup | `memscope serve` listens on `127.0.0.1:5700` and serves `web/dist`. Use `--listen` and `--web-dir` for different local values. |
| Journal credentials | Supply `DATABASE_URL` and `MEMSCOPE_READ_TOKEN` from the deployment's secret configuration. The benchmark launcher supplies these automatically. |
| Reference replay overrides | The optional root `.env` selects the Workbench, PostgreSQL, and Qdrant ports and the local llama.cpp URL. The launcher passes the discovered native endpoints and an SDK token and Journal origin to the Target. |

[Reference replay instructions](../examples/benchmark-agent/README.md#run-a-case)

Use distinct source identities of 1 to 128 ASCII letters, digits, hyphens, or underscores. Supply distinct bearer credentials with at least 24 printable non-space ASCII characters. Core assigns the reporting source from the ingest credential and rejects a batch if any event falls outside that grant. In the preview, the local operator can investigate evidence from both sources in the Journal. Release queries require the Project, Target, execution and referenced content authorization checks described in the architecture. [MVP roadmap](roadmap.md)

The reference deployment supplies the Mem0 profile automatically. The reference adapter matches it to the installed release and materialized storage and provider configuration without calling Mem0. It reports the matched observation boundaries in the local trace. `GET /v1/settings` shows the authorized deployment registration and omits credentials. They describe the approved configuration. Use recorded events and resolved references to establish the evidence available for a particular task. A profile describes observation of existing calls. Side-effect-free native reads, active execution, and repair require their own qualification. [Source grants](../crates/memscope-core/src/journal/sources.rs) · [Capability model](architecture.md#capture-evidence-during-existing-target-operations)

### Open the local Workbench

Use `/workbench` for Overview and follow authorized evidence links to open the Inspector. Use **Browse activity** to inspect observations outside an investigation.

The browser submits the Workbench token to `POST /v1/session` on the server's own origin. The response sets a host-only, HttpOnly, SameSite=Strict cookie at `/v1`. JavaScript keeps an opaque cache identifier and the CSRF token in memory. `GET /v1/session` restores those values on refresh. One session lasts up to 12 hours and restarting the process expires its sessions. `DELETE /v1/session` requires the matching Origin and `X-CSRF-Token`. A valid session permits investigation, public rule management, and check submission. Ingest and MCP authenticate independently of browser sessions. This serving profile binds to local HTTP. A TLS deployment with Secure cookies requires separate configuration and acceptance.

`GET /v1/settings` reports the workflows currently exposed by the server. Availability describes the deployment. Check actual Journal evidence for the coverage of any source or run. `GET /v1/updates` opens an authorized browser event stream. A `changed` notice follows an accepted Journal append, SDK connection confirmation, or a committed public check or Finding change. The Workbench rereads durable resources after a notice or reconnect. Revocation emits `session-ended` and ends the stream. Notifications can coalesce and carry no evidence. [Workbench architecture](architecture.md#workbench)

### Manage public rules

Sign in with the Workbench token and open **Rules**. Choose **New rule** to start a draft or **Edit rule** to review a change to an active binding. Core verifies the operator credential on every management request.

| Method and resource | Operation |
| --- | --- |
| `GET /v1/specifications/management` | Return open drafts and registered sources from this Journal. |
| `POST /v1/specifications/check`, `POST /v1/specifications/format` | Analyze a `version` and exact UTF-8 `source` with the same compiler or formatter as the CLI. Return the version, SHA-256, compiler environment, and positioned diagnostics or formatted text. |
| `GET /v1/specifications/drafts/{id}`, `POST /v1/specifications/drafts` | Read the latest saved document or append a draft using its expected revision and a request ID. Save invalid source as a draft. Supplying binding choices validates and freezes an exact proposal for review. |
| `POST /v1/specifications/drafts/discard` | Close an exact unapproved draft revision. |
| `GET /v1/specifications/{id}/{revision}/binding` | Read the public approval settings, selected declaration and referenced criteria as the basis for an edit. |
| `POST /v1/specifications/approve` | Activate the reviewed draft only if the draft, source digest, binding digest, and expected current approval still match. A replacement closes the previous admission interval at the same committed boundary. |
| `POST /v1/checks/approvals/revoke` | Revoke the named current public approval and retain its historical evidence and results. |

Explicit approval creates a new immutable RuleRef. Editing only binding settings reuses the approved source artifact. Held evaluation is available through the database owner entry point. On an uncertain draft save, retry the original request ID with the same body. A stale proposal returns a conflict and requires review of the latest binding. Source checks and formatting operate on source bytes and the fixed type environment.

### Register a task authentication boundary

When your Target provides an authenticated task entry, qualify that boundary with a positive and a missing-evidence control. Set `execution_authentication` in the deployment capture file before the Journal's first start. Its `issuer` is the identity authority and its `method` names the mechanism the Target actually uses. Each value is 1 to 128 printable, non-space ASCII characters. Reuse the same registration on restart. To try a different authority during development, start a fresh Journal.

Core accepts this evidence only on `task_started` from that Execution Hook, with an exact issuer and method match. The registration appears in the existing source queries under the Journal read grant. The grant lets the Hook report evidence and requires the deployment to keep its ingest credential with the trusted producer. Journal read access, Target resource access, and native writes have separate authorization. [SDK task entry](../python/sdk/README.md#observe-a-task)

### Register an isolated native write scope

For an isolated writer that has passed qualification, prepare its registration before the dedicated Journal's first start. Substitute the actual native scope for `COLLECTION`.

```sh
memscope native-write-scope prepare COLLECTION
memscope serve --native-write-registration memscope-native-write.json
```

The prepare command generates the lifecycle ID and creates a new `memscope-native-write.json`. It rejects an existing file. The deployment must enforce one writer, bind the credential to that writer, and qualify its completed native positions. Keep the registration with the Journal and pass its scope and lifecycle to the qualified adapter through trusted deployment configuration. Reuse the same registration when restarting that Journal. If the native scope is recreated, prepare a fresh registration and use a fresh Journal. Ordinary observation starts with `memscope serve`.

A confirmed mutation from this scope can carry `native_write` with `native_scope`, `scope_lifecycle`, and the completed `position` as a canonical unsigned decimal string. Use an actual `operation_id` and session. For a directly identified update, `previous` contains the predecessor's source-local `event_id`, its native `position`, and the exact `text` returned by the native operation's existing pre-state read. The adapter must have evidence that the referenced write supplied that pre-state. If a missed write, deletion, or reused identity makes continuity uncertain, omit `previous`. The exact historical query resolves the claim when both writes are available. Core requires the same source, native record, scope and lifecycle, matching before text and position, and no observed intermediate native write. A mismatch or unavailable reference leaves the write readable with its relationship unresolved. [Native validation controls](mem0-capture.md#verify-a-direct-version-transition)

## Import a verified snapshot

Use the local administrative command with `DATABASE_URL` set to an initialized Journal database on an IP loopback address or Unix socket. This command requires database access. The HTTP ingest grants permit live observations, and the snapshot import uses the local administrative path.

```sh
memscope snapshot import --manifest MANIFEST_JSON --artifact-dir ARTIFACT_DIRECTORY
```

Prepare the manifest from the adapter's approved native readback while the isolated Target is quiescent. It declares `schema_version` 1, the registered Backend Adapter `source_id`, an immutable `event_id`, `readback`, and `snapshot`. The snapshot includes the `native_scope`, the verified `scope_lifecycle` UUID, the actual `captured_at` time, the decimal Journal position `through`, and its `through_event` reference.

| `readback.kind` | Required evidence |
| --- | --- |
| `record` | One `native_id` and its exact `text`. This supplies positive evidence only. The reference may use the latest journal event at or before the cutoff, or null if no event had committed. |
| `inventory` | An ordered `records` array with each member's immutable `event_id`, `native_id`, and exact `text`. Supply the whole declared scope, up to 256 records within the 64 KiB import manifest limit. The cutoff must name the actual committed task entry. An empty array represents a verified empty scope. |

The `artifacts` list contains the files the qualified preparation workflow used, with each file's `name`, decimal `byte_length`, and lowercase `sha256`. The command verifies each file and binds the manifest to the registered source and Journal boundary before writing the observation. The authorized operator establishes native consistency and the record's scope. The imported record receives its own immutable observed version. Other records keep their existing evidence and uncertainty. A later unconfirmed acknowledgement leaves the snapshot state as known if all of its reported slots were already recorded at the snapshot cut. [Adapter capabilities](architecture.md#capture-evidence-during-existing-target-operations) · [Snapshot observation fixture](../tests/contracts/snapshot-observations.json)

The operator is responsible for verifying that the approved native inventory is complete at that task boundary. The Journal verifies artifact identities and the recorded task entry, then commits the members and one `StateObserved` anchor atomically. An identical retry returns the same anchor receipt. Its `members` references are owned by the anchor's source. Run an approved `StateObserved` rule on the anchor. Missing inventory coverage or unavailable member bodies leave the check inconclusive. Runner restore uses its separate verified native artifact. [Native snapshot control](mem0-capture.md#verify-a-paired-native-snapshot) · [MemSpec snapshot rules](memspec.md#required-information-in-a-snapshot)

## Observation fields

Replay disposable workloads to regenerate older captures that lack the required retrieval operation identity.

An ingest receipt acknowledges a committed Journal record. The Target supplies the captured evidence, and the Journal verifies references against that evidence.

| Fields | Source and use |
| --- | --- |
| `schema_version`, `events`, `contents`, `gaps` | The SDK declares version 1. A batch can carry up to 32 observations, 32 content records, and 32 gap reports. Submit a chunk-only or report-only batch with an empty `events` array. The HTTP body limit is 64 KiB per batch. |
| `event_id` | The producer’s stable, source-local event UUID. Retries reuse this ID and its normalized payload. A different payload for the same ID is a conflict. |
| `producer_id`, `producer_epoch`, `sequence` | Live ingestion requires UUIDv4 identifiers for the collector and its epoch. `sequence` is optional and orders observation attempts within that epoch. It accepts canonical nonnegative decimal strings through `9223372036854775807`. Administrative snapshot imports omit producer fields. |
| `session_id` | The actual Target session when supplied. Absence leaves the session unknown. |
| `run_id` | Canonical task UUID in the observation envelope when the actual task association was propagated. Core checks consistent session evidence across the registered sources in the run. Task start, context use, and task result require this field. |
| `authentication` | Optional task-start envelope evidence. `principal.issuer` scopes the identity, `principal.subject` contains the subject identifier established by the Target, and `method` records how the Target authenticated it. Subject identifiers can use up to 128 UTF-8 bytes and must exclude control characters. The task-start event itself is the immutable authentication evidence reference. |
| `operation_id` | A source-local UUID for one actual operation. Operation, Retrieval and every Mutation require it. It must differ from the event ID. Confirmed changes and a subsequent failure of the same native call share one operation ID. [Observation contract](https://github.com/CuB3y0nd/memscope/issues/41) |
| `request_context.business_time` | Captured reference time with a `date` (`YYYY-MM-DD`) or precise `instant` (an RFC 3339 timestamp with an explicit offset), an optional known `timezone` (an IANA zone or UTC offset), and the source and event reference in `basis`. `basis.fields` maps each supplied value to a JSON Pointer in the original input. The Run projection confirms the time when those pointers resolve to matching and consistent values in the complete authorized input of the same task start. |
| `payload.kind` | The type of observed operation. It determines validation and what the Workbench can show. |

| Event kind | Payload fields and what they establish |
| --- | --- |
| `operation` | Extraction records `extract` with `new_messages`, `recent_messages`, and `existing_memories`. Actual tool use records `tool` with the submitted tool name and approved arguments. Status and visible output belong to the observed call. A returned operation alone establishes no native commit. |
| `mutation` | `native_id` identifies the affected record in its registered source. A write requires `change: "write"`, its captured `text` and optional `native_times`. Core assigns it an immutable version ID. A confirmed deletion carries `change: "delete"` and has null text and no timestamps. It creates an event for the native identity and leaves the authorized historical versions available. |
| `state_observed` | A locally imported positive observation carries the actual `native_id`, `text`, and verified `snapshot` boundary. It establishes a historical state within the stated scope. |
| `retrieval` | Read the original event for the native search identity. Use the event ID and result slot for a context origin. `query` records the search input. `hits` preserves up to 20 entries in native order, including duplicates. Every hit carries `native_id` and `text`. A qualified adapter can supply `mutation_event_id` when native evidence identifies the exact recorded write in that source. Core checks the reference, native ID, and text. The Mem0 adapter currently leaves this field empty. |
| `task_started` | `input` carries authorized entry evidence with its capture status. Reference application requests can carry the real prepared question and request correlation in the permitted input. Use correlation to locate the associated task within an authorized execution, separately from business identity. |
| `context_use` | `invocation_id` identifies one observed model request. A new request has a distinct identity. `request` and `response` describe visible client evidence, with the model when observed. `memories` carries actual injected fragments and reported recall sources. Core checks each source, task, session, retrieval event and slot before returning a verified link. `mapping_coverage` reports whether the adapter captured a declared complete mapping, some mappings, or unknown coverage. A complete mapping requires a qualified assembly boundary and an unchanged actual text request. Core separately verifies the planned invocation, coverage and sources for a memory check. |

The Journal deployment may qualify an Execution Hook for the single-decision memory check through `complete_context_mapping`. Enable this only for a verified application path with one actual decision invocation and exhaustive memory assembly capture. The tool-free Benchmark Agent provisioner grants it for that path. The ingest credential and the producer's mapping flag alone confer no such qualification.
| `task_result` | `outcome` records normal return, failure, or cancellation at the actual terminal boundary. `output` carries the captured JSON value when available. Independent checks assess correctness. |

The Journal stores each captured write or snapshot body once as a verified content object owned by that event's `memory_body` field. The version projection contains identity and position only. Authorized event and version reads and search use that same object. Retrying an event compares the retained body too. Deleting a native record preserves the historical object. This storage field is internal and cannot be submitted as a chunk attachment.

When maintenance removes only a body and both endpoints remain authorized, event, version and preview reads retain their identities and return `text: null`. Previously verified recall slots and predecessor links remain navigable. A new claim cannot be verified against the missing body. Search skips unavailable bodies. An exact retry cannot restore the text. No automatic retention period or public erasure operation is enabled.

Read an event's `received_at` as the Journal server's receipt time. Read `native_times` from the exact version to find the backend timestamps captured for that write. Missing fields mean the available evidence cannot establish those times. Business reference time, native lifetime, and independent fact validity carry separate evidence. A client-side request establishes a visible boundary. Establishing processing by the provider requires further evidence. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

Extraction inputs and output each carry a `status`. `available` and `truncated` carry captured `text` up to 4 KiB in UTF-8. An empty available value is valid evidence. `not_captured` records an omission by the source, and `unavailable` records an evidence gap. The reference adapter captures the selected fragments by default. It leaves system instructions, request headers, and hidden reasoning outside this observation. Supply only fields permitted by the source's data scope.

### Report capture coverage

The SDK assigns a sequence before trying to capture an observation. It reports an affected range using `gap_id`, `producer_id`, `producer_epoch`, `first_sequence`, `last_sequence`, and `reason`. The three identifiers use canonical UUIDv4 strings. Both sequence endpoints are inclusive. When known, `session_id` and `run_id` describe the scope reported by the producer. The ingest grant supplies the source identity. Retries reuse the same report ID and fields. The Journal stores reports as metadata, separately from the observed events and their receipts. A batch conflicts when observations or overlapping reports assign different known tasks or sessions to the same sequence in one stream. Reports with omitted scope and consistent overlapping reports remain valid. A definite loss also conflicts with a committed observation in its range.

| Reason | What the report establishes |
| --- | --- |
| `capture_failed` | The producer attempted to capture evidence and could not create the observation. |
| `queue_full` | The producer could not enqueue the observation. |
| `acknowledgement_unconfirmed` | Delivery ended without a verified receipt. The original observation may already be in the Journal. |

Sequence values order capture attempts within one producer epoch. Journal positions order what the Journal knew. Native operation order requires evidence from the backend. A stopped process or a lost report can leave an unreported gap, so contiguous observed positions and empty report lists establish no completeness claim. [Shared coverage types](../crates/memscope-protocol/src/coverage.rs)

The Core's `Journal::reconcile_capture` operator check compares one finite producer's claimed end with the registered source's committed rows at an explicit Journal position. It counts observed and missing sequence positions, distinguishes definite loss from uncertain receipts in that interval, and detects rows or reports beyond the claimed end. A receipt can remain uncertain after its observation commits. Verified capture coverage still requires an authenticated execution attempt and expected source roster. [Core reconciliation](../crates/memscope-core/src/journal/coverage/reconciliation.rs)

### Attach longer evidence

Use attached content for task output, model requests and responses, tool output, and the three extraction input fields and response. The event retains its observed boundary, and its manifest identifies the event and exact field. The manifest carries the captured byte length as a decimal string, chunk count, and SHA-256 digest. Its `complete` flag is false if the source observed only a prefix.

Send indexed UTF-8 chunks of at most 8 KiB each. A content object can span batches. Retries reuse identical manifests and indexed bytes. The Journal reports `available` after verifying the complete content. It reports `partial` when chunks are missing or the source observed only a prefix. Available chunks remain readable with the event's grant. Queue pressure can leave incomplete evidence while the Target continues operating.

An event list flags attached content with `has_content`. Event details and Run context, result, and tool call responses expose `contents` summaries. Each summary carries the field, status, declared byte and chunk counts, and received chunk count. An inline placeholder for an attached field is interpreted together with its summary. Read chunks by the authorized parent source, event, field, and index. A bounded inline model request or response uses index zero at the same field owner. A bare content reference supplies no read authority. The Workbench loads attached bytes after expansion.

An authorized returned tool operation stores short output inline. The SDK uses `tool_output` for approved output larger than 4 KiB. The field follows `capture_output` and belongs to the original tool event, even when the same text appears in a later model request. A failed tool operation has no returned output field. Use a fresh development Journal to accept the expanded v1 set of fields.

The preview accepts one start, one result, and distinct model invocation observations per local run. A backend search can establish the run before the task entry arrives. Conflicting session claims or duplicate invocation identities under a different event reject the transaction. An absent start leaves the task entry unobserved. An absent result leaves the outcome unknown, including when a process exits before capture or delivery. An absent authentication field leaves the caller unknown. Historical configuration requires separate evidence. A link can resolve after the Backend Adapter delivers a delayed recall or write. Captured facts such as model output can be inputs to a registered independent check. A release `CheckResult` comes from an independently approved specification and actual evidence. [Shared observations](../crates/memscope-protocol/src/observation/mod.rs) · [Independent check design](architecture.md#diagnose-with-independent-evidence)

Use a fresh database with the current development schema. Retain any earlier Journal separately and use its matching code revision to inspect its evidence.

## Journal API

Every path in the table starts with `/v1`. Pass the Workbench token as a bearer credential for queries and the reporting source's ingest token for the append request. The health request is public on the local listener.

| Operation | Arguments and result |
| --- | --- |
| `GET /health` | `status` is `ok` with HTTP 200 when the Journal responds within one second, or `unavailable` with HTTP 503 otherwise. This tests PostgreSQL access. |
| `POST /events` | Accepts the observation batch. Each receipt contains `event_id` for the producer and the committed Journal `position`. Identical retries return the original positions. |
| `GET /events` | Page stored observations in descending Journal order. `include_runs=true` includes task starts, submitted requests and results. `limit` and `after` bind the page to its query and knowledge boundary. |
| `GET /events/{source_id}/{event_id}` | Resolves one authorized observation in the named source, regardless of event kind. |
| `GET /events/{source_id}/{event_id}/content/{field}/{index}` | Reads one authorized chunk from the named parent event and field. A missing chunk returns 404. |
| `GET /memory-versions/{version_id}` | Retrieves one immutable historical version by its Journal-assigned ID. |
| `POST /memories/search` | Searches retained versions with a JSON body containing a `query` string of 1 to 128 Unicode scalar values. Returns up to 100 matches in descending Journal receipt order. Invalid input returns `invalid_search_query`. A database deadline returns `search_timeout` (503). |
| `GET /memory-versions/{version_id}/head` | Resolves the native identity behind the selected version and reports what the Journal can establish about its current state. |
| `GET /runs/{source_id}/{run_id}` | Reads entry, native recall, context, tool operations, result, and capture coverage for a run in the named Execution Hook source. Optional `through` selects an inclusive Journal position. |
| `GET /findings` | Lists up to 32 independently confirmed public rule violations for the current binding and input of each subject. Each row includes a reviewer-approved `summary` when its underlying evidence remains available, or null. `truncated` indicates additional matches. |
| `GET /findings/{id}/{revision}` | Opens an immutable Finding revision, its current applicability and the explanation explicitly published for it, when available. |
| `GET /findings/{id}/{revision}/memory-use` | Returns one verified model request for this exact current Finding and the Journal cut needed to open it, or `null` when no qualified use is available. Requires the Workbench read grant. |
| `GET /findings/{id}/{revision}/experiments` | Lists comparisons published for this exact Finding. Each check includes the approved rule, the recorded memory count or task termination, the required and observed decisions, and known gaps. |
| `GET /checks/approvals/{id}/{revision}` | Read the fixed statement of a registered check or the selected declaration and resolved criteria of a specification. An unknown or held revision returns 404. |
| `GET /sources/{source_id}/coverage` | Reads retained capture and delivery reports for an authorized source at an inclusive Journal boundary. |
| `GET /settings` | Reports supported workflows and authorized `capture_sources` with the registered source IDs and optional qualified profile. |
| `GET /memory-versions/{version_id}/uses` | Pages verified uses of the exact version in descending Journal order. |

| Response | Fields and what they establish |
| --- | --- |
| Journal event | `source_id` scopes links. `position` orders committed evidence. `received_at` is the Journal’s UTC receipt time. `observation` contains the original event. `recall_versions` holds the resolved version ID or `null` for each original recall slot, or an empty list for other events. Optional `observed_version_id` links a write or state observation to the version it captured. |
| Observed version | `source_id` scopes the native identity and capture event. `version_id` is assigned by the Journal and retained across retries and index rebuilds. `native_id` identifies the Target record and `text` holds its historical content. `captured_by` is the original capture event ID, which the workbench uses with `source_id` to open the event. Optional `native_times` comes from that same event. |
| Memory search | `versions` contains up to 100 exact observed versions. `truncated` is true when more versions matched. Search relevance means only a literal text match; it establishes neither current state nor semantic relevance to a task. |
| Version transition | On exact version reads, `previous_version_id` links the directly preceding historical version if the Journal verified the scoped native evidence. This relationship describes that update only. The current-state query has separate evidence requirements. |
| Memory call failure | The Backend Adapter records a failed or cancelled `memory` operation with the action (`add`, `update` or `delete`). A mutation detail can link to its `failure_event_id` at the same source, operation, run and session within the read boundary. A failure does not undo an observed commit or imply that the task failed. |
| Operation detail | `operation_writes` contains up to 20 confirmed writes with explicit, verified extraction references and indicates when more exist. A write detail exposes `operation_event_id` when the same relation is verified. See [write provenance](#write-provenance). |
| Deletion history | `deletion_history.versions` contains the retained `version_id` and `text` pairs from matching writes for the deletion's source and native ID. It is empty when no matching write is available within the read boundary. Event lists include one preview and event details include up to 20 versions in reverse Journal order. `truncated` indicates that more matching versions exist within the boundary. The order of the record's native operations remains unverified. |
| Current state | `known_at_snapshot` links the verified evidence and its capture time. Later evidence that may affect the record yields `unknown` with `unverified_after_snapshot` and preserves the snapshot reference. For observed writes, the reasons are `no_verified_baseline` or `unordered_writes`. Where available, `deletion` links to recorded deletion evidence for the write's source and native ID. A read failure has its own HTTP status. |
| Run | `source_id`, `run_id`, and `session_id` identify and relate local evidence. `start` and `result` are `null` when their observation is absent. `contexts` lists up to eight most recently received requests in ascending Journal receipt order. `contexts_truncated` indicates that older observed requests are outside this response. |
| Run recalls | `recalls.searches` lists up to five native searches from the registered Backend Adapter for the same run and session. The list is newest first by Journal receipt. Each search carries the original source and event IDs, the captured query, and up to 20 hits in the original native order, including duplicates. Each hit carries its native ID and captured text. Its `version_id` is `null` when the original write cannot be verified. An empty search list indicates missing recall evidence. A recorded search with no hits shows an observed empty response. `recalls.truncated` indicates older matching searches in the Journal. |
| Run start | `event_id` links to the task entry. `input` carries the recorded value or its capture status. Authentication appears when observed. Business time appears when Core verifies the exact fields of that authorized input at the selected Journal position. Missing, incomplete or inconsistent evidence leaves it unknown. |
| Run context | The response identifies the recorded invocation at the client boundary. Use the captured request, response, and reported memory fragments with their individual verified recall origins. Original writes stay unresolved until Core can verify their versions. |
| Run tools | `tools` lists up to eight most recently received tool observations in ascending Journal receipt order. `tools_truncated` indicates older matching observations. Each entry names the original `event_id`, `tool_name`, and observed `status` and carries available `arguments` and `output`. Optional `contents` summarizes attached output owned by that event. |
| Run result | `event_id` links to the terminal observation. `outcome` and the available `output` establish the observed task termination independently from individual model requests. |
| Recorded use | `source_id`, `run_id`, and `session_id` locate the run. `context_event_id` links to the client request capture. `position` and `received_at` place that observation in the Journal. A verified use establishes inclusion in context. A behavioral effect needs independent evaluation. |
| Source coverage | `source_id` and `through` identify the scope and Journal boundary. `gaps` contains the newest 32 matching entries at most, each with the report's committed `position` and original `report`. `truncated` identifies additional matching reports. `status` is `partial` when the scope has a definite reported loss and `unknown` otherwise. |
| Page | `events` or `uses` holds the requested rows. `through` is the inclusive Journal boundary used to resolve rows and their links. `next_cursor` is an opaque continuation or `null` at the end. |
| Error | `error` identifies a Core rejection. The HTTP status distinguishes unauthorized access, missing resources, invalid batches or pagination, conflicting evidence, and Journal failures. HTTP decoding and body-limit errors use the transport’s own responses. |

Positions and boundaries are decimal strings to preserve PostgreSQL integer precision in JavaScript. They order what the Journal knew. Native occurrence order and a business fact’s effective time need independent evidence. Pages accept `limit` from 1 to 100 with a default of 20. Pass `next_cursor` as `after` for the same resource, parameters, and listener session. Refresh to establish a new boundary, including after server restart. [HTTP transport](../crates/memscope-server/src/transport/http/mod.rs) · [Journal integration tests](../tests/integration/journal/)

A public result with outcome `violated` creates a Finding revision in the same transaction as the check. The rule and subject identify the investigation. The Finding identifies an exact approved rule, result, and event at the check’s recorded Journal position. Corrections and revocation take superseded violations out of the current inbox. Their exact references remain readable under the same grants as the historical check. Pending, satisfied, inconclusive, inapplicable, and private results create no inbox entries. A violation establishes the result of the approved check. Claims about cause have a separate evidence requirement. An authenticated Workbench receives a payload-free invalidation after a public Finding changes and reads the durable result again.

A Finding reports the kind of observation checked and whether an approved
comparison is currently published for that revision. The comparison shares
the exact checked declarations and confirmed observations of state or
termination under the owner’s publication. Arm bodies and independent
inputs stay in their owning Journals. From the Finding, authorized readers
can open the original observation and any retained memory in its snapshot.

`GET /v1/findings/{id}/{revision}/experiments` reads up to eight explicitly
published comparisons for an exact authorized Finding. A known Finding with
no approved comparison returns an empty list. Unknown, erased, and private
Findings return the same not-found response. Each comparison has a pinned
identity and result revision with separate control and treatment slots. Each
slot describes its required outcome and actual stored check and boundary.
A missing arm is null and the result is inconclusive. An authenticated
update causes a reread after publication or withdrawal. The origin grants
read access to the comparison summary. Arm checks, observations, and their
content remain in their owning Journals. When the local owner explicitly
approves text publication for a verified write recovery, the optional
`recovery` object contains the exact original and replacement memory, one
selected input string for each planned task, and the actual answers from
both copies. It carries no arm access or repair authority.
The optional `demo_approval` records separately granted permission for the
named demo, an expiry in decimal Unix seconds, and the current disposition
of that permission. It describes approval only. The local owner CLI is
the approval entry point. Browser and MCP access do not authorize it.
[Comparison publication](runner-isolation.md#verify-a-recovery-from-a-reviewed-write)

Coverage reads use the current Journal boundary by default. Pass a previously returned `through` to keep the same cut when comparing evidence. To narrow a read to one inclusive sequence range, supply all four query parameters `producer_id`, `producer_epoch`, `first_sequence`, and `last_sequence`. A report that overlaps the selection keeps its original range. The status takes account of definite losses across the requested scope, even when those reports fall outside the 32 returned details. An unconfirmed acknowledgement alone leaves the status `unknown`. [Coverage integration test](../tests/integration/journal/cases/ingest/producer_coverage.py)

A run response includes `coverage.through`, the inclusive Journal position shared by its task observations, resolved links, and capture reports. Pass a previously returned position as `?through=42` to read an earlier boundary. Omit `through` to read at the current boundary. A run without committed observations by the chosen position returns `not_found`, even when later events or gap reports name it. A future position returns `invalid_evidence_request`. The HTTP query rejects a malformed or repeated `through` as `invalid_page_query`. Canonical positions use decimal strings from `0` through `9223372036854775807` without signs, whitespace, or leading zeroes.

Run entry, result, recall, context, and verification of the referenced recall slot and write use only eligible records through the chosen position. For events visible at that position, attached content availability reflects the database snapshot of the authorized read. Content-only delivery can make chunks available independently of the observation position. Workbench links from recorded evidence carry its Journal position so the same URL reopens the same point. A run link without a position opens the latest evidence. [Run coverage tests](../tests/integration/journal/cases/queries/run_coverage.py)

`coverage.sources` contains the registered Backend Adapter and Execution Hook in that order. Each shows up to eight reports through the chosen position whose recorded task **and** session match the authorized run. Each returned report carries its original identity, stream, affected range, and reason. The parent run supplies its scope. A definite loss yields `partial` even if its details are older than the returned limit. Unconfirmed acknowledgement and the absence of a report leave the source `unknown`. A source-wide or session-only report cannot establish loss for an individual run. HTTP and typed MCP inspection use the same Core task read.

In the Workbench, **Pin current Journal position** keeps the selected run at the observation boundary shown by its current read. The URL carries the position as a decimal string. Reloading the URL reuses it. **Return to latest** resumes live reads for that run. A stored check opens its observed event and then the Run at the check's saved position. Unrelated evidence opens at its own position. An invalid link keeps its task selected for recovery through **Return to latest**. Use the link within the Journal history that supplied it.

Search compares Unicode case-folded literal text from the registered backend source. Space and punctuation keep their literal meaning. The POST body carries the query, and the Workbench keeps it in the active page's memory. The HTTP result includes exact versions, their original capture references, and retained text. The MCP tool uses the same query and returns references. A completed empty result covers the retained text in that source. Capture gaps and retention can leave additional Target evidence unavailable. `truncated` indicates more than 100 matching versions. The index helps queries with usable trigrams. PostgreSQL limits the search statement to 750 ms when a term requires more work. [PostgreSQL trigram indexes](https://www.postgresql.org/docs/19/pgtrgm.html)

### Write provenance

To investigate a persisted memory, open its `captured_by` event. A write links to its extraction when capture provides an explicit `extraction_event_id` and the Journal verifies the returned extraction within the same source, producer epoch, operation, session and run. The producer sequence must place the extraction before the write. A late extraction becomes available in a fresh read when both events are visible. When an extraction cannot be verified, the committed write remains readable and Workbench shows the gap. A source-fidelity check also requires complete and applicable inputs for the specific claim.

### Local MCP reads

From a trusted local client, connect to `/mcp` with Streamable HTTP and the Workbench token. Each tool calls the same authorized Core evidence operation used by HTTP. Analyst connects through its own scoped relay.

| Tool input | Evidence returned |
| --- | --- |
| `get_finding` with `id` and an exact decimal-string `revision` | The same historical Finding, approved explanation and current applicability as `GET /v1/findings/{id}/{revision}`. The offline Analyst relay admits a specific Finding revision. Its supporting Check and events require their own grant to read. |
| `search_memories` with `query` | The exact memory and capture references that match the shared literal search, in Journal receipt order and subject to the search limit. |
| `inspect_evidence` with an `event` reference and its `source_id` and `event_id` | Event kind, committed position, receipt time, run link, content availability, and the same verified extraction reference as the HTTP write detail. |
| `inspect_evidence` with a `memory` reference and a full MemoryRef | Original capture reference, exact version identity, retained byte count and observed native times. The local live storage supports opaque native IDs with no established generation. |
| `inspect_evidence` with a `run` reference, `run_id`, and optional `through` | Observed entry, bounded recall and context references, recorded outcome, and the same task coverage and verified context links used by the HTTP run read at that position. Native recall metadata carries exact recall event references. Missing or truncated observations remain explicit. |
| `inspect_evidence` with a `check` reference and exact `check_id` | `kind: check` and the same immutable public result as `GET /v1/checks/{check_id}` in `result`. The preview Analyst relay requires an exact Check grant in addition to any Run grant. |

For a historical task inspection, pass `through` in the run reference, for example `{"reference":{"kind":"run","run_id":"…","through":"42"}}`. An explicitly supplied position must be a canonical string. Null and noncanonical values are invalid MCP tool parameters. A valid position beyond the current Journal boundary returns `invalid_evidence_request`.

The extraction can own a `model_request` attachment under `inputs.request`
for the provider request as submitted. It uses the same chunk manifest and
event authorization as existing recorded content. The resolver uses only
complete, still-available content at the selected check basis. Field
summaries provide the inspection view of individual fragments.

To expand one field through its owning event, provide a section of kind `event_content` with `field`, zero-based `index` and `maximum_bytes`. An oversized chunk returns `content_budget_exceeded`. To read the start of a version's frozen text, use `memory_text` with `maximum_bytes`. It returns a UTF-8 bounded excerpt and a truncation flag. Select from 1 to 8192 bytes. Inspecting metadata and searching omit bodies. An invalid combination of reference and section returns `invalid_evidence_request`. An unknown or inexact reference returns `not_found`. [MCP transport](../crates/memscope-server/src/transport/mcp.rs) · [HTTP and MCP verification](../tests/integration/journal/cases/queries/mcp.py)

An extraction's content summaries cover inline and attached fields. Read a captured inline field at index `0` through the same event and field authorization as an attached chunk. Use the summary to distinguish available bytes from a captured prefix. A captured empty field is readable as an empty string. A field without recorded content has no readable slot.

## Verify the contract

The protocol suite validates every JSON batch in the cross-language fixture directory against the current wire shape. Verify historical reads, authorization, late links, and storage behavior on the disposable Journal. [Cross-language observation fixtures](../tests/contracts/)

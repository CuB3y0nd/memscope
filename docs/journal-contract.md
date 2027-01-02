# Local Journal API preview

Use this reference to run and inspect the development build. Its HTTP API uses `/v1` and each ingest batch declares `schema_version: 1`. After an incompatible development change, start a fresh disposable database and replay its trusted observations. Preserve retained evidence separately with its matching code revision. [Shared contract ADR](adr/0004-share-core-across-transports.md)

Replay disposable datasets captured with a business-time `basis` that has no
`fields` mapping. The original events need exact input field positions under
the current development contract. [Business time ADR](adr/0007-verify-business-time-against-captured-input.md)

## Release contract acceptance

The [runtime protocol](../crates/memscope-protocol/src/observation/mod.rs)
defines `Operation`, `StateObserved`, `Mutation`, `Retrieval`, `TaskStarted`,
`ContextUse`, and `TaskResult`. Each authorized stream can report bounded
coverage gaps using a source, producer, epoch, and sequence range. A check
records its actual subject, approval, independent input, and knowledge
boundary. Later evidence can support a new assessment while the earlier
result remains available. See the [field inventory](memory-evidence.md#field-inventory).

The release also requires exact content and evidence references within
their authorization scopes, multiple recorded calls per task, and shared
Core operations for HTTP, Web, and MCP. The browser reloads durable
resources after an update notification. See the
[Journal design](architecture.md#journal-and-historical-queries) and
[roadmap](roadmap.md).

## Prepare and run a check

The local Workbench operator can approve and run public checks and supply
independent references. Use the Workbench session or send the
`MEMSCOPE_READ_TOKEN` bearer credential from a trusted local client.
Browser POSTs require a matching `Origin` and `X-CSRF-Token`. A Target's
ingest grant cannot authorize any of these operations. Private evaluation
and independent review require the Journal owner connection. See
[Check recorded memory and task behavior](checks.md) for a walkthrough.

A `CheckRef` contains `id` and a decimal-string `revision`. An `EventRef`
contains `source_id` and `event_id`. Together they identify one registration.
Use `check` and `subject` for these references in requests. A `check_id`
identifies one immutable result from that registration.

| Operation | Contract |
| --- | --- |
| `GET /v1/checks/sources` | Lists registered source IDs as `id` with their `kind` of `backend` or `execution`. |
| `GET /v1/checks/templates` | Lists supported presets, questions, source and subject kinds, admission options, reference requirements, and investigation settings. |
| `POST /v1/checks/preview` | Takes proposed `approval` settings and one actual `subject`. Reads an example even for a proposed Continuous check. It reserves no request ID and creates no work. |
| `GET /v1/checks/approvals` | Lists up to 64 active public approvals, including `check`, `name`, `source_id`, `subject_kind`, `mode`, and `requires_reference`. |
| `POST /v1/checks/approvals` | Accepts the settings and a UUID `request_id`. Include `replaces` with the exact current approval for an edit. Returns the approved `CheckRef` with HTTP 201. |
| `GET /v1/checks/approvals/{id}/{revision}` | Returns the preset, stored question, resolved `statement`, reference policy, and investigation settings, including for an earlier public revision. |
| `POST /v1/checks/approvals/revoke` | Takes a `CheckRef` directly. Disables that public approval and returns the same reference. |
| `POST /v1/checks/prepare` | Takes `check` and `subject`. Returns the approval, current input, up to eight reusable references, `can_run`, evidence preview, gaps, and latest registration. This is a read-only operation. |
| `POST /v1/checks/reviews/{job_id}` | Requires a deployment grant and current Workbench authority. Accepts the [same verified decision](../crates/memscope-protocol/src/check/review.rs) as owner review for one public write. Returns its immutable `CheckResult`. |
| `POST /v1/checks/inputs` | Freezes independent `texts` and provenance for the specified check and source scope. Use a `Planned` slot or an explicit `Subject` binding. Returns `data` and any applicable `input` with HTTP 202. |
| `POST /v1/checks` | Takes `check`, `subject`, `expected_input`, and UUID `request_id`. Core binds any approved reference, selects the Journal boundary, and registers the attempt atomically. Returns a registration with HTTP 202. |
| `GET /v1/checks/pending` | Lists up to 50 active public registrations whose latest attempt is pending or inconclusive, pending first. Each item identifies `check`, `subject`, `through`, and `age_seconds`. A null `check_id` denotes pending work. `truncated` indicates more items. |
| `GET /v1/checks/{check_id}` | Reads one completed public result with its exact approval, `check_name`, subject, input revision, `through`, `checked_at`, `method`, `method_version`, requirements, gaps, and outcome. Pending, private, and unknown results return HTTP 404. |

### Check whether a write preserves its source

For a source-fidelity preview, send a body like the following. Replace
`SOURCE_ID` and `WRITE_EVENT_ID` with the registered backend and the actual
write's event ID. Generate a fresh UUID for each approval operation.

```json
{
  "approval": {
    "request_id": "c42eb2d9-6b48-42ec-9503-e66ca47577be",
    "name": "Preserve the speaker's uncertainty",
    "source_id": "SOURCE_ID",
    "preset": "source_fidelity",
    "question": {
      "kind": "custom",
      "text": "Does the memory preserve the speaker and any uncertainty?"
    },
    "mode": "continuous",
    "investigation": {
      "trigger": "manual",
      "initial_evidence": ["stored_memory", "source_message"]
    }
  },
  "subject": {"source_id": "SOURCE_ID", "event_id": "WRITE_EVENT_ID"}
}
```

Use `{"kind":"preset"}` to keep the template question. The name accepts up
to 100 UTF-8 bytes. The custom question, optional approval `basis`, and
optional investigation `question` each accept up to 1,024 UTF-8 bytes. Core
stores the template investigation question if you omit it. For public
source-fidelity checks, the investigation trigger can be `manual` or
`on_confirmed_violation`. Initial evidence can include `stored_memory`,
`source_message`, and `model_use`, each at most once. An empty list selects
no initial evidence. These settings govern the Analyst's starting context.
The independent check still requires complete direct evidence.

Preview returns the subject, inclusive `through` position, `evidence`,
`gaps`, `requests`, and `review_bytes`. Each evidence entry includes its
owning `event`, descriptive `role`, zero-based `slot`, full byte count,
bounded `text`, and `truncated`. The display includes up to 512 UTF-8 bytes
per slot and 4,096 bytes total. Omitted text can be null. Core preserves
duplicate occurrences and limits the entire review batch to 65,536 text
bytes. A larger batch stays inconclusive. The counters describe requested
predicates and text, independent of provider token counts and charges.

For the qualified Mem0 2.2.1 extraction, Core verifies the
[write provenance](#write-provenance) and the complete stock request.
It retains the summary, recent messages, recent extraction outputs,
existing memories, new messages, and observation date in their original
roles and order. The check concerns one committed write. A deletion
selected for this check yields `not_applicable`.

To activate the settings, submit only the `approval` object to
`POST /v1/checks/approvals`. Continuous checks admit matching commits
strictly after approval. A replacement closes the earlier interval at
the same committed position. For an active Continuous write check, the
Journal can revisit an unresolved registration when the exact extraction
or final verified request packet arrives. A changed dependency can produce
another attempt without overwriting the previous result. Approval and
registration do not dispatch a model.

### Supply independent data and retry a submission

Use `expected_input: null` if preparation returned no current binding.
Otherwise send the exact `current.input`. To approve a reference in the
same request, supply `reference` and `confirm_applicability: true`.
For a correction, also supply `replace_existing: true`.

- `reference.kind` of `New` takes `texts` and a `source` with kind
  `Attestation`, `ExistingContent`, or `Excerpt`. Include an exact original
  excerpt and its origin when applicable.
- `reference.kind` of `Reuse` takes `data` with the approved ID and revision
  under this check. Core verifies its ownership and applicability.
- A reference accepts up to 64 nonblank strings and 32,768 bytes for the
  complete JSON array after serialization. Core preserves the order and
  whitespace. The approval must allow attestations or explicitly empty
  arrays before you can use them.
- The independent owner can freeze held benchmark data and a planned
  `task_input` before execution. Core verifies the recorded start, actual
  subject, and fixed scope before accepting reuse. See
  [Independent input revisions](checks.md#independent-input-revisions).

A registration returns its logical `id`, any bound `input`, and `status`.
For `pending`, use the `job_id` for an
[independent review](checks.md#review-an-independent-request).
For `evaluated`, use `check_id` to read the result. A verified job can
retain both identifiers. `method` distinguishes `local` resolution from
`independent_review`.

After an uncertain submission, retry the original request ID and body.
Core rechecks current authority. A stale revision or changed request with
the same ID returns HTTP 409 (`check_conflict`). Reopen preparation before
making a different submission. Invalid settings return 400
(`invalid_check`), denied authority or insufficient provenance returns 403,
unknown or hidden subjects return 404, and unsupported evidence capabilities
return 422 (`check_capability_unavailable`). HTTP decoding and size failures
use transport errors. See the [check types](../crates/memscope-protocol/src/check.rs)
and [reference types](../crates/memscope-protocol/src/check/reference.rs).

### Review one public write

With `memscope-server --allow-write-review` the local operator may judge active,
public memory integrity jobs. For an eligible pending subject, `checks/prepare`
returns `review.request_sha256` and `review.support`. The preview now contains
all admitted inputs in original slot order at the frozen job cutoff. Otherwise
`review` is null. The ordinary preview limits still apply outside a granted review.

Submit one decision. A positive answer cites a nonempty source slot for
`source` or the single actual claim at index zero for `stored_memory`.
A negative or uncertain answer has no positive witness. The optional
`publication` on a violation requires a reason and unambiguous literal
excerpts from the write and a user turn of the submitted conversation.
A missing publication keeps the independent basis private.
An identical retry returns the retained result. A different decision
conflicts. Other families and held jobs cannot be reviewed through this
operation. [Review a write](checks.md#review-a-write-in-workbench)

### Read usage and set the review budget

Use `GET /v1/overview?zone=Asia%2FShanghai&days=7` with the Workbench read grant
to read current open Findings, repair offers, waiting checks, and a priority list
of up to five Findings. The current counts include all applicable public Findings
before the display limit. An offer requires a registered target and the server's
existing repair-decision grant. The latest published comparison determines the
current workflow state. Verified memory use is a link to the submitted version.

The trend supports 7 or 30 calendar days in a named time zone. Counts are exact
decimal strings. It groups each retained public check decision by its recorded
decision time. It includes satisfied, violated and inconclusive decisions and
omits pending and not-applicable checks. `GET /v1/overview/checks?zone=Asia%2FShanghai&day=2026-12-24`
opens those results in descending decision order. Pass the returned `next` as
`after` to continue that day. An empty calendar day counts as zero observed
decisions. A reported capture gap is shown separately from the chart.

Overview's `usage` groups MemScope Codex attempts by local day and by role.
`analyst` covers investigations. `review` includes screening, independent
review, verification and related diagnostic turns. A batched attempt counts
once. Attempts with known dispatch time use that time. Imported and manually
reported work uses the date of its latest receipt. Local Target and other
local inference receipts are excluded. Failed and cancelled attempts count.
The aggregate reports estimated Credits and the number of attempts without a
final estimate. Token totals include
available final counters. Cached input is a subset of input. Median turn
time uses final attempts with a measured positive elapsed duration. The
independent owner reconciles cumulative receipts under the same attempt ID.

Kimi receipts preserve actual remote token buckets without inferring a price
from membership quota. They are excluded from the Codex chart and reference
USD estimate. Complete unpriced receipts consume the separate call allowance;
incomplete receipts pause further dispatch until the owner reconciles them.

Overview prices final Codex token buckets against a pinned reference table in
USD. The table covers normal Standard-speed turns for supported models and
uses the published Enterprise USD model rates for comparison. It prices
uncached input, cached input, and output separately. Other recorded speeds,
unknown models, and missing final token buckets leave that USD estimate
unavailable. `reference_usd` sums available estimates, and
`unpriced_usd_attempts` reports coverage for the window and each day.
[OpenAI USD rate card](https://help.openai.com/en/articles/20001415-chatgpt-rate-card-for-enterprise-usd-pricing#standard-rates-by-model)

The `use_timing` list reports up to five recent, qualified model requests for
currently reviewed, exact memory versions. Each entry links the public
Finding and the original model request at its authorized cut. Signed
`seconds` subtracts the Finding's decision time from the request's Journal
receipt. Capture and delivery delays can affect the interval. Live warning
lead time requires a qualified observation clock at actual submission.

`GET /v1/operations` returns the saved `budget`, authorized model choices
and current `online` admission state. The review queue is available at
`GET /v1/checks/pending`.

The `models` array contains the available Codex and dedicated Kimi aliases,
labels and reasoning efforts. Save either role's exact `analyst` or `reviewer`
profile with the budget. A `kimi-code/` alias dispatches through Kimi; other
catalog aliases dispatch through Codex. Core requires the reservation's
provider, model and effort to match that saved profile and current catalog.

To change the local budget, send the current `revision`, `allow_credits`,
`credit_limit`, `unpriced_call_limit`, and `deadline_seconds` to
`POST /v1/operations/budget`. Use an unsigned decimal string with up to ten
whole digits and six fractional digits for the Credit limit. Enabling Credits
requires a positive limit. Use 0 to 64 for the independent unpriced call limit;
zero grants no unpriced calls and other values bound attempts without
asserting a price or included quota. Use an integer from 1 to 900 for the
deadline in seconds. A stale revision conflicts. The response returns the
updated operations summary.

A new deployment starts with spending and unpriced calls off and a 180-second deadline.
**Settings** suggests 5 Credits after opt-in. No deployment can send data
solely because an operator edits a budget.

| Online state | Meaning |
| --- | --- |
| `manual_only` | No eligible local enrollment. |
| `paused` | An enrolled check exists, but neither Credits nor unpriced calls are allowed. |
| `estimated` | The authorized local worker can request one reservation per eligible job within its provider-specific Credit or unpriced-count boundary. In-flight work can exceed the threshold. |
| `pending_receipt` | An attempt is incomplete, or a Codex attempt lacks a final price or charge. New attempts wait for reconciliation. |
| `limit_reached` | Known Codex charges and estimates reached the Credit limit, or recorded Kimi attempts exhausted the unpriced call limit. |

The Journal treats the included quota as unknown. A budget change keeps
prior usage. Only the deployment owner can enroll an exact continuous public
source check with automatic investigation preparation. Replacement or
revocation invalidates that enrollment. Screening reservations must name
distinct pending jobs from one enrollment. The worker records each charged
attempt once, locks the current budget and rejects overlapping or stale work.
See the [operations types](../crates/memscope-protocol/src/operations.rs).

## Register capture sources

Each local Journal database serves one Target and one execution environment. Start the server with the private registration using `memscope-server --capture-config FILE`. In that file, `sdk.token` is an independently generated SDK token. Set `sdk.sources` to `backend`, `execution`, or `both`. Backend enrollment requires a qualified `backend_profile`. The separate `execution_capture` flags `input`, `output`, and `request` default to false and control task/tool input, task/tool output, and model request/response content respectively. The Journal enforces these limits for inline content and attachments. The deployment gives the application only its SDK token and Journal origin. [SDK setup](../python/sdk/README.md#connect-the-sdk) · [Reference launcher](../benchmarks/walkthrough/README.md)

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
| Journal startup | `memscope-server` listens on `127.0.0.1:5700` and serves `web/dist`. Use `--listen` and `--web-dir` for different local values. |
| Journal credentials | Supply `DATABASE_URL` and `MEMSCOPE_READ_TOKEN` from the deployment's secret configuration. The benchmark launcher supplies these automatically. |
| Reference replay overrides | The optional root `.env` selects the Workbench, PostgreSQL, and Qdrant ports and the local llama.cpp URL. The launcher passes the discovered native endpoints and an SDK token and Journal origin to the Target. |

[Reference replay instructions](../benchmarks/walkthrough/README.md#follow-the-evidence)

Use distinct source identities of 1 to 128 ASCII letters, digits, hyphens, or underscores. Supply distinct bearer credentials with at least 24 printable non-space ASCII characters. Core assigns the reporting source from the ingest credential and rejects a batch if any event falls outside that grant. In the preview, the local operator can investigate evidence from both sources in the Journal. Release queries require the Project, Target, execution and referenced content authorization checks described in the architecture. [MVP roadmap](roadmap.md)

The reference deployment supplies the Mem0 profile automatically. The reference adapter matches it to the installed release and materialized storage and provider configuration without calling Mem0. It reports the matched observation boundaries in the local trace. `GET /v1/settings` shows the authorized deployment registration and omits credentials. They describe the approved configuration. Use recorded events and resolved references to establish the evidence available for a particular task. A profile describes observation of existing calls. Side-effect-free native reads, active execution, and repair require their own qualification. [Source grants](../crates/memscope-core/src/journal/sources.rs) · [Capability model](architecture.md#capture-evidence-during-existing-target-operations)

### Open the local Workbench

Use `/workbench` for Overview and follow authorized evidence links to open the Inspector. Use **Browse activity** to inspect observations outside an investigation.

The browser submits the Workbench token to `POST /v1/session` on the server's own origin. The response sets a host-only, HttpOnly, SameSite=Strict cookie at `/v1`. JavaScript keeps an opaque cache identifier and the CSRF token in memory. `GET /v1/session` restores those values on refresh. One session lasts up to 12 hours and restarting the process expires its sessions. `DELETE /v1/session` requires the matching Origin and `X-CSRF-Token`. A valid session permits investigation, public check approval, and check submission. Ingest and MCP authenticate independently of browser sessions. This serving profile binds to local HTTP. A TLS deployment with Secure cookies requires separate configuration and acceptance.

`GET /v1/settings` reports the workflows currently exposed by the server. The `analyst` flag requires an enrolled, active public check. See `/v1/operations` for its budget status. The `apply` flag reports whether this deployment accepts repair decisions. Eligibility and one-time approval are checked separately for each target. Check actual Journal evidence for the coverage of any source or run. `GET /v1/updates` opens an authorized browser event stream. A `changed` notice follows an accepted Journal append, SDK connection confirmation, or a committed public check or Finding change. The Workbench rereads durable resources after a notice or reconnect. Revocation emits `session-ended` and ends the stream. Notifications can coalesce and carry no evidence. [Workbench architecture](architecture.md#workbench)

`GET /v1/tasks` returns the most recent 100 Agent task starts and their
recorded terminal outcomes at one Journal position. Verified change notices
from the registered administrative entry are evidence for memory changes
and remain available by their event and run references. The task list is
independent of the separate, paginated observation list. A task without
a recorded result has a null outcome. Opening a task from Overview or
Traces follows the current run as observations arrive. Evidence links
that specify a saved position keep that boundary.

The operations budget stores separate `analyst` and `reviewer` model
profiles alongside the deadline and Credits policy. A new turn must use
the profile for its role in the exact budget revision it reserves. Updating
the profiles applies to future turns and preserves existing usage receipts.
`GET /v1/operations` includes the model labels and supported reasoning
settings published by the local Codex account discovery worker. The
browser can choose from that projection. It cannot provide its own model
catalog. A catalog or pricing gap prevents dispatch until the operator's
selection can be verified and metered.

### Register a task authentication boundary

When your Target provides an authenticated task entry, qualify that boundary with a positive and a missing-evidence control. Set `execution_authentication` in the deployment capture file before the Journal's first start. Its `issuer` is the identity authority and its `method` names the mechanism the Target actually uses. Each value is 1 to 128 printable, non-space ASCII characters. Reuse the same registration on restart. To try a different authority during development, start a fresh Journal.

Core accepts this evidence only on `task_started` from that Execution Hook, with an exact issuer and method match. The registration appears in the existing source queries under the Journal read grant. The grant lets the Hook report evidence and requires the deployment to keep its ingest credential with the trusted producer. Journal read access, Target resource access, and native writes have separate authorization. [SDK task entry](../python/sdk/README.md#observe-a-task)

### Register an isolated native write scope

Before starting a dedicated Journal, the deployment owner provisions the
qualified scope and a fresh storage lifecycle in the registration file.
Supply that file with `memscope-server --native-write-registration FILE`.
The deployment must enforce one writer, bind the credential to that writer, and qualify its completed native positions. Keep the registration with the Journal and pass its scope and lifecycle to the qualified adapter through trusted deployment configuration. Reuse the same registration when restarting that Journal. If the native scope is recreated, prepare a fresh registration and use a fresh Journal. Ordinary observation starts with `memscope-server`.

A confirmed mutation from this scope can carry `native_write` with `native_scope`, `scope_lifecycle`, and the completed `position` as a canonical unsigned decimal string. Use the original `operation_id` and preserve the session when available. Set `update` to `false` only for an observed creation, to `true` for an observed update, and omit it when unknown. For a directly identified update, `previous` contains the predecessor's source-local `event_id`, its native `position`, and the exact `text` returned by the native operation's existing pre-state read. The adapter must have evidence that the referenced write supplied that pre-state. If a missed write, deletion, or reused identity makes continuity uncertain, omit `previous`. The exact historical query resolves the claim when both writes are available. Core requires the same source, native record, scope and lifecycle, matching before text and position, and no observed intermediate native write. A mismatch or unavailable reference leaves the write readable with its relationship unresolved. [Native validation controls](mem0-capture.md#verify-a-direct-version-transition)

For a completed single-point Mem0 upsert, `native_write.user_scope` can carry the opaque user partition from the persisted native payload. Its scope is the registered backend and collection lifecycle. Agent-scoped, batch, deletion, and incomplete observations omit it. The field does not confer authorization and cannot be inferred from conversation text or the session ID.

An evolution Finding for a verified creation includes the trusted notice
and uses `null` for `transition.prior_version_id`. An evolution Finding for
an update includes the verified prior version as well as the notice.

### Verify which version a search returned

The owner can qualify `recall_revision` in the backend profile only alongside `write` and `recall` and an isolated native write registration. The SDK receives `revision_scope` on the approved backend grant. The source needs to guarantee that search revisions and completed write positions are comparable for a record and that the store cannot be replaced within that registration. A name or an instance token alone cannot prove continuity. [Protected Runner control](runner-isolation.md#qualify-exact-recall-inside-a-protected-native-copy)

A hit can carry `native_revision` with `native_scope`, `scope_lifecycle` and `position`. Positions are canonical unsigned 64-bit decimal strings, including zero. Core rejects a scope outside the grant. At the authorized read cut it checks both original events, the source, scope, lifetime, record, native position and body. A hit with no position, a missing write or a mismatched body stays visible with an unresolved version. Later evidence may qualify a new read. A fixed historical cut never borrows a later write. The SDK never submits an event ID as proof of which write a hit returned.

## Import a verified snapshot

The trusted local worker imports a manifest and the corresponding directory
over its private process interface. It needs access to the initialized Journal
and local artifacts. Neither a browser nor an MCP caller may supply a path.
[Worker contract](../crates/memscope-server/src/bin/memscope-worker/main.rs)

Prepare the manifest from the adapter's approved native readback while the isolated Target is quiescent. It declares `schema_version` 1, the registered Backend Adapter `source_id`, an immutable `event_id`, `readback`, and `snapshot`. The snapshot includes the `native_scope`, the verified `scope_lifecycle` UUID, the actual `captured_at` time, the decimal Journal position `through`, and its `through_event` reference.

| `readback.kind` | Required evidence |
| --- | --- |
| `record` | One `native_id` and its exact `text`. This supplies positive evidence only. The reference may use the latest journal event at or before the cutoff, or null if no event had committed. |
| `inventory` | An ordered `records` array with each member's immutable `event_id`, `native_id`, and exact `text`. Supply the whole declared scope, up to 256 records within the 64 KiB import manifest limit. The cutoff must name the actual committed task entry. An empty array represents a verified empty scope. |

The `artifacts` list contains the files the qualified preparation workflow used, with each file's `name`, decimal `byte_length`, and lowercase `sha256`. The command verifies each file and binds the manifest to the registered source and Journal boundary before writing the observation. The authorized operator establishes native consistency and the record's scope. The imported record receives its own immutable observed version. Other records keep their existing evidence and uncertainty. A later unconfirmed acknowledgement leaves the snapshot state as known if all of its reported slots were already recorded at the snapshot cut. [Adapter capabilities](architecture.md#capture-evidence-during-existing-target-operations) · [Snapshot observation fixture](../tests/contracts/snapshot-observations.json)

The operator is responsible for verifying that the approved native inventory is complete at that task boundary. The Journal verifies artifact identities and the recorded task entry, then commits the members and one `StateObserved` anchor atomically. An identical retry returns the same anchor receipt. Its `members` references are owned by the anchor's source. Run the approved `effective_state` check on the anchor. Missing inventory coverage or unavailable member bodies leave the check inconclusive. Runner restore uses its separate verified native artifact. [Native snapshot control](mem0-capture.md#verify-a-paired-native-snapshot) · [Snapshot evidence](checks.md#required-information-in-a-snapshot)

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
| `operation` | An extraction records `extract` with `new_messages`, `recent_messages` and `existing_memories`. The actual submitted `request` can use a `model_request` attachment. Its complete, qualified input supplies the ordered source roles for independent review. Actual tool use records `tool` with the submitted tool name and approved arguments. Status and visible output belong to the observed call. A returned operation alone establishes no native commit. |
| `mutation` | `native_id` identifies the affected record in its registered source. A write requires `change: "write"`, its captured `text` and optional `native_times`. Core assigns it an immutable version ID. An optional `extraction_event_id` identifies the actual supplying extraction, subject to producer, sequence, operation and task scope checks. A confirmed deletion carries `change: "delete"` and has null text and no timestamps. It creates an event for the native identity and leaves the authorized historical versions available. |
| `state_observed` | A locally imported positive observation carries the actual `native_id`, `text`, and verified `snapshot` boundary. It establishes a historical state within the stated scope. |
| `retrieval` | Read the original event for the native search identity. Use the event ID and result slot for a context origin. `query` records the search input. `hits` preserves up to 20 entries in native order, including duplicates. Every hit carries `native_id` and `text`. An optional [native revision](#verify-which-version-a-search-returned) lets Core resolve the recorded write. The ordinary Mem0 profile supplies `null`. |
| `task_started` | `input` carries authorized entry evidence with its capture status. Reference application requests can carry the real prepared question and request correlation in the permitted input. Use correlation to locate the associated task within an authorized execution, separately from business identity. |
| `context_use` | `invocation_id` identifies one observed model request. A new request has a distinct identity. `request` and `response` describe visible client evidence, with the requested model when observed. It can be a routing alias. `memories` carries actual injected fragments and reported recall sources. Core checks each source, task, session, retrieval event and slot before returning a verified link. `mapping_coverage` reports whether the adapter captured a declared complete mapping, some mappings, or unknown coverage. A complete mapping requires a qualified assembly boundary and an unchanged actual text request. Core separately verifies the planned invocation, coverage and sources for a memory check. |
| `task_result` | `outcome` records normal return, failure, or cancellation at the actual terminal boundary. `output` carries the captured JSON value when available. Independent checks assess correctness. |

The Journal deployment may qualify an Execution Hook for the single-decision memory check through `complete_context_mapping`. Enable this only for a verified application path with one actual decision invocation and exhaustive memory assembly capture. The tool-free Benchmark Agent provisioner grants it for that path. The ingest credential and the producer's mapping flag alone confer no such qualification.

The Journal stores each captured write or snapshot body once as a verified content object owned by that event's `memory_body` field. The version projection contains identity and position only. Authorized event and version reads and search use that same object. Retrying an event compares the retained body too. Deleting a native record preserves the historical object. This storage field is internal and cannot be submitted as a chunk attachment.

When maintenance removes only a body and both endpoints remain authorized, event, version and preview reads retain their identities and return `text: null`. Previously verified recall slots and predecessor links remain navigable. A new claim cannot be verified against the missing body. Search skips unavailable bodies. An exact retry cannot restore the text. No automatic retention period or public erasure operation is enabled.

Read `received_at` on events and recorded uses as the Journal server's UTC receipt time in `YYYY-MM-DD HH:MM:SS` format. Assign UTC before converting it to the viewer's local time. The receipt does not establish when a fact became effective. Read `native_times` from the exact version to find the backend timestamps captured for that write. Missing fields mean the available evidence cannot establish those times. Business reference time, native lifetime, and independent fact validity carry separate evidence. A client-side request establishes a visible boundary. Establishing processing by the provider requires further evidence. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

Extraction inputs and output each carry a `status`. `available` and `truncated` carry captured `text` up to 4 KiB in UTF-8. An empty available value is valid evidence. `not_captured` records an omission by the source, and `unavailable` records an evidence gap. The reference adapter captures the selected fragments by default. It leaves system instructions, request headers, and hidden reasoning outside this observation. Supply only fields permitted by the source's data scope.

For recent messages, an application-owned Mem0 message name can carry a
task-input reference. The adapter records at most ten
`recent_message_sources` at exact UTF-8 body offsets only when the native
history reads agree with the submitted transcript. Core validates a cited
offset against the reviewed user message, then checks the referenced original
task’s input pointer, session, and business-time basis at the Finding’s cut.
Unlinked message text and the date of the later extraction do not certify
the older task’s time.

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

The preview accepts one start, one result, and distinct model invocation observations per local run. A backend search can establish the run before the task entry arrives. Conflicting session claims or duplicate invocation identities under a different event reject the transaction. An absent start leaves the task entry unobserved. An absent result leaves the outcome unknown, including when a process exits before capture or delivery. An absent authentication field leaves the caller unknown. Historical configuration requires separate evidence. A link can resolve after the Backend Adapter delivers a delayed recall or write. Captured facts such as model output can be inputs to a registered independent check. Core derives a `CheckResult` from the exact approved question and the applicable evidence. [Shared observations](../crates/memscope-protocol/src/observation/mod.rs) · [Independent check design](architecture.md#diagnose-with-independent-evidence)

Use a fresh database with the current development schema. Retain any earlier Journal separately and use its matching code revision to inspect its evidence.

## Journal API

For approvals, review work, and usage, see [Prepare and run a check](#prepare-and-run-a-check). Every path in the table starts with `/v1`. Pass the Workbench token as a bearer credential for queries and the reporting source's ingest token for the append request. The health request is public on the local listener.

| Operation | Arguments and result |
| --- | --- |
| `GET /health` | `status` is `ok` with HTTP 200 when the Journal responds within one second, or `unavailable` with HTTP 503 otherwise. This tests PostgreSQL access. |
| `POST /events` | Accepts the observation batch. Each receipt contains `event_id` for the producer and the committed Journal `position`. Identical retries return the original positions. |
| `GET /events` | Page stored observations in descending Journal order. `include_runs=true` includes task starts, submitted requests and results. `include_snapshots=false` excludes snapshots before pagination. `limit` and `after` bind the page to its filters and knowledge boundary. |
| `GET /events/{source_id}/{event_id}` | Resolves one authorized observation in the named source, regardless of event kind. |
| `GET /events/{source_id}/{event_id}/content/{field}/{index}` | Reads one authorized chunk from the named parent event and field. A missing chunk returns 404. |
| `GET /memory-versions/{version_id}` | Retrieves one immutable historical version by its Journal-assigned ID. |
| `POST /memory-versions/diff` | Compares two full MemoryRefs in caller-selected order. The JSON body contains `reference`, `against`, an explicit inclusive `through`, and `maximum_bytes` from 1 to 8192 per side. Returns original captures, body coverage, bounded ordered text segments, and native timestamp differences. |
| `POST /memories/search` | Searches retained versions with a JSON body containing a `query` string of 1 to 128 Unicode scalar values. Returns up to 100 matches in descending Journal receipt order. Invalid input returns `invalid_search_query`. A database deadline returns `search_timeout` (503). |
| `GET /memory-versions/{version_id}/lineage` | Returns the exact version and its verified native predecessors and successors at one Journal cutoff. Optional `through` fixes the cut. `maximum_hops` accepts 1 to 8 per direction and defaults to 4. `changes` lists up to four currently published cross-record withdrawal findings whose evidence fits the cut, with references to the earlier write, the change notice, and the replacement write. These links establish separate writes and their relationship to the notice. Native deletion has its own evidence. |
| `GET /memory-versions/{version_id}/head` | Resolves the native identity behind the selected version and reports what the Journal can establish about its current state. |
| `GET /runs/{source_id}/{run_id}` | Reads entry, native recall, context, tool operations, result, and capture coverage for a run in the named Execution Hook source. Optional `through` selects an inclusive Journal position. |
| `GET /checks/pending` | Lists public pending and recently settled checks. Provide both `approval_id` and `revision` to select one authorized approval before applying the queue's limit. |
| `GET /findings` | Lists up to 32 independently confirmed public check violations. Supply both `source_id` and `event_id` to restrict the list to one exact observation before applying the limit. Each row includes a reviewer-approved `summary` when its evidence remains available. `truncated` indicates additional matches. |
| `GET /findings/inbox` | Pages current public violations and inconclusive checks by decision time. The `items` contain either a `violation` with its Finding `entry`, or an `inconclusive` result with its exact `check` and a nullable observation `preview`. Pass the returned `next` check identity as `after` for the next page. |
| `GET /findings/{id}/{revision}` | Opens an immutable Finding revision, its current applicability and the explanation explicitly published for it, when available. |
| `GET /findings/{id}/{revision}/evidence` | Returns approved excerpts, the exact extraction reference, a verified conversation selection, and the original message’s verified `source_time` when available. The Workbench read grant is required. |
| `GET /findings/{id}/{revision}/investigation` | Previews the starting evidence for a current public Finding. Before preparation, returns up to eight recent completed tasks with verified use of the reviewed version. A focused investigation identifies its exact selected reply. Unavailable content has a null body. |
| `POST /findings/{id}/{revision}/investigation` | Records the operator's explicit preparation. Send an empty object to start from the reviewed write or `task_result` containing the exact `source_id` and `event_id` to start from a qualified reply. Core verifies the submitted memory version and fixes the task and Journal cutoff. Repeating the same preparation preserves it. A different selection conflicts with existing preparation. The browser requires its normal operator session and CSRF validation. |
| `GET /findings/{id}/{revision}/proposal` | Read one unverified [Analyst suggestion](analyst-runtime.md#inspect-a-suggestion) under the Finding grant. It contains a hypothesis, `affected_task`, `normal_task`, prediction, optional replacement, fixed cutoff and server-resolved citation ranges. Returns `null` without current authorization for the complete supporting record. |
| `GET /findings/{id}/{revision}/memory-use` | Returns one verified model request for this exact current Finding and the Journal cut needed to open it, or `null` when no qualified use is available. Requires the Workbench read grant. |
| `GET /findings/{id}/{revision}/experiments` | Lists comparisons published for this exact Finding. Each check includes the approved question, the recorded memory count or task termination, the required and observed decisions, and known gaps. |
| `GET /sources/{source_id}/coverage` | Reads retained capture and delivery reports for an authorized source at an inclusive Journal boundary. |
| `GET /settings` | Reports supported workflows and authorized `capture_sources` with the registered source IDs and optional qualified profile. |
| `GET /memory-versions/{version_id}/uses` | Pages verified uses of the exact version in descending Journal order. |

| Response | Fields and what they establish |
| --- | --- |
| Journal event | `source_id` scopes links. `position` orders committed evidence. `received_at` is the Journal’s UTC receipt time. `observation` contains the original event. `recall_versions` holds the resolved version ID or `null` for each original recall slot, or an empty list for other events. Optional `observed_version_id` links a write or state observation to the version it captured. |
| Observed version | `source_id` scopes the native identity and capture event. `version_id` is assigned by the Journal and retained across retries and index rebuilds. `native_id` identifies the Target record and `text` holds its historical content. `captured_by` is the original capture event ID, which the workbench uses with `source_id` to open the event. Optional `native_times` comes from that same event. |
| Memory search | `versions` contains up to 100 exact observed versions. `truncated` is true when more versions matched. Search relevance means only a literal text match; it establishes neither current state nor semantic relevance to a task. |
| Version lineage | `versions` follows native write order. Each node gives the version, capture event, session and receipt time. `previous_version_id` links nodes in the returned chain. `unverified_predecessor` marks a claimed link without sufficient evidence at this cutoff. `limited` means a verified chain continues beyond this result. Bodies are read separately. |
| Version diff | `before` and `after` preserve the caller's order and full exact references; they do not establish native order or a direct transition. Each `body.status` is `complete`, `partial`, or `unavailable`, with its retained `byte_length` when known. `text.changed` is null if either body is unavailable. Text segments are a bounded comparison prefix. `native_times` reports each available timestamp independently; an attribute's `changed` is null when either value is unavailable. |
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

A public result with outcome `violated` creates a Finding revision in the same transaction as the check. The Finding identifies the exact approval, result, and observed event at the check’s recorded Journal position. Corrections and revocation take superseded violations out of the current inbox. Their exact references remain readable under the same grants as the historical check. The Workbench list also links to current inconclusive checks. These entries open the original check without creating a Finding revision. Repair verification has its own outcome and does not change the original check. An authenticated Workbench receives a payload-free invalidation after a public check or Finding changes and reads the durable result again.

A completed trusted change that creates a new record can also start a state-evolution check on a distinct earlier version. Core admits a bounded set from the same recorded user partition and checks receipt continuity and later mutations at the frozen cut. Each check binds the earlier write and the later creation independently of direct revision checks. The reviewer decides whether the authorized notice actually withdraws the earlier claim. A positive result identifies the earlier version as the Finding and protection target. Its later Change Notice and any separately verified Original Notice remain accessible as distinct evidence references. An opted-in protection index suspends prior clearance for that exact earlier version while the new qualified check is unresolved.

The pending queue can identify a frozen job with `job_id`. Passing that ID to `checks/prepare` reads the exact approved observation and cutoff for the job. Core also checks the requested approval and subject. The selector keeps independent reviews of the same version distinguishable in Workbench and in recorded playback.

A Finding reports the kind of observation checked and whether an approved
comparison is currently published for that revision. The comparison shares
the approved questions and confirmed observations of state or
termination under the owner’s publication. Arm bodies and independent
inputs stay in their owning Journals. From the Finding, authorized readers
can open the original observation and any retained memory in its snapshot.
A state transition Finding links the prior version and the authenticated
notice verified at the check's recorded position. An execution source
may register a trusted change subject together with its existing
authentication issuer and method. Core verifies the source and input
against that registration. `get_finding` exposes the same evidence
references under the existing MCP read grant.
The independent review may also publish a headline, a reason, and exact
excerpts. For state evolution, the source slots address the previous version
and the approved notice, or just the notice for a creation. The publication
can select up to four distinct excerpts, including several from one input
when the fact and its conditions appear in different passages. Core verifies
each quotation against the checked text and
exposes the explanation under the existing Finding read grant.
The automated evaluator chooses numbered passages from those exact inputs.
Only the selected captured text is eligible for highlighting.

Finding excerpts split literal text into `before`, `highlight`, and `after`.
The source excerpt contains only the user message with the approved selection.
The highlight identifies whether the selected bytes came from new messages or
the qualified recent messages in the same extraction request.
`earlier` and `later` mark omitted text within that same record. The Journal
returns `null` when the approved review or checked text cannot be verified.
The optional conversation selection names a UTF-16 position and the digest of
the exact checked conversation. Workbench matches the captured content before
highlighting and displays neighboring messages in the authorized extraction.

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
For a passed, disclosed recovery with a separately registered stopped instance,
`repair_offer` describes the eligible target, its label and any decline.
A server started with `--allow-repair-decisions` accepts
`POST /v1/experiments/{id}/{revision}/decision` with
`{"target_id":"…","decision":"approve"}` or `"decline"` from its same-origin
Workbench session with CSRF protection. A bearer token alone cannot decide.
The first decision wins. A repeat, a changed target or a withdrawn offer
conflicts. Approval creates one ten-minute claim for that exact comparison.
Only a separate executor may consume it and recheck the native preconditions.
The `repair_approval` field reports target, expiry and actual application
state. A decline leaves no application grant.
[Comparison publication](runner-isolation.md#verify-a-recovery-from-a-reviewed-write)

Coverage reads use the current Journal boundary by default. Pass a previously returned `through` to keep the same cut when comparing evidence. To narrow a read to one inclusive sequence range, supply all four query parameters `producer_id`, `producer_epoch`, `first_sequence`, and `last_sequence`. A report that overlaps the selection keeps its original range. The status takes account of definite losses across the requested scope, even when those reports fall outside the 32 returned details. An unconfirmed acknowledgement alone leaves the status `unknown`. [Coverage integration test](../tests/integration/journal/cases/capture/producer_coverage.py)

A run response includes `coverage.through`, the inclusive Journal position shared by its task observations, resolved links, and capture reports. Pass a previously returned position as `?through=42` to read an earlier boundary. Omit `through` to read at the current boundary. A run without committed observations by the chosen position returns `not_found`, even when later events or gap reports name it. A future position returns `invalid_evidence_request`. The HTTP query rejects a malformed or repeated `through` as `invalid_page_query`. Canonical positions use decimal strings from `0` through `9223372036854775807` without signs, whitespace, or leading zeroes.

Run entry, result, recall, context, and verification of the referenced recall slot and write use only eligible records through the chosen position. For events visible at that position, attached content availability reflects the database snapshot of the authorized read. Content-only delivery can make chunks available independently of the observation position. Workbench links from recorded evidence carry its Journal position so the same URL reopens the same point. A run link without a position opens the latest evidence. [Run coverage tests](../tests/integration/journal/cases/tasks/coverage.py)

`coverage.sources` contains the registered Backend Adapter and Execution Hook in that order. Each shows up to eight reports through the chosen position whose recorded task **and** session match the authorized run. Each returned report carries its original identity, stream, affected range, and reason. The parent run supplies its scope. A definite loss yields `partial` even if its details are older than the returned limit. Unconfirmed acknowledgement and the absence of a report leave the source `unknown`. A source-wide or session-only report cannot establish loss for an individual run. HTTP and typed MCP inspection use the same Core task read.

In the Workbench, **Pin current Journal position** keeps the selected run at the observation boundary shown by its current read. The URL carries the position as a decimal string. Reloading the URL reuses it. **Return to latest** resumes live reads for that run. A stored check opens its observed event and then the Run at the check's saved position. Unrelated evidence opens at its own position. An invalid link keeps its task selected for recovery through **Return to latest**. Use the link within the Journal history that supplied it.

Search compares Unicode case-folded literal text from the registered backend source. Space and punctuation keep their literal meaning. The POST body carries the query, and the Workbench keeps it in the active page's memory. The HTTP result includes exact versions, their original capture references, and retained text. The MCP tool uses the same query and returns references. A completed empty result covers the retained text in that source. Capture gaps and retention can leave additional Target evidence unavailable. `truncated` indicates more than 100 matching versions. The index helps queries with usable trigrams. PostgreSQL limits the search statement to 750 ms when a term requires more work. [PostgreSQL trigram indexes](https://www.postgresql.org/docs/19/pgtrgm.html)

### Write provenance

To investigate a persisted memory, open its `captured_by` event. A write links to its extraction when capture provides an explicit `extraction_event_id` and the Journal verifies the returned extraction within the same source, producer epoch, operation, session and run. The producer sequence must place the extraction before the write. A late extraction becomes available in a fresh read when both events are visible. When an extraction cannot be verified, the committed write remains readable and Workbench shows the gap. A source-fidelity check also requires complete and applicable inputs for the specific claim.

### Local MCP reads

Use the [private prepared-investigation server](analyst-runtime.md#investigate-a-prepared-finding)
for an Analyst. Its grant excludes general lookup, independent decisions
and execution. This section describes the separate general read service.

From a trusted local client, connect to `/mcp` with Streamable HTTP and the Workbench token. Each tool calls the same authorized Core evidence operation used by HTTP. Analyst connects through its own scoped relay.

| Tool input | Evidence returned |
| --- | --- |
| `get_finding` with `id` and an exact decimal-string `revision` | The same historical Finding, approved explanation and current applicability as `GET /v1/findings/{id}/{revision}`. The offline Analyst relay admits a specific Finding revision. Its supporting Check and events require their own grant to read. |
| `search_memories` with `query` | The exact memory and capture references that match the shared literal search, in Journal receipt order and subject to the search limit. |
| `inspect_evidence` with an `event` reference and its `source_id` and `event_id` | Event kind, committed position, receipt time, run link, content availability, and the same verified extraction reference as the HTTP write detail. |
| `inspect_evidence` with a `memory` reference and a full MemoryRef | Original capture reference, exact version identity, retained byte count and observed native times. The local live storage supports opaque native IDs with no established generation. |
| `inspect_evidence` with a `memory` reference and the `memory_lineage` section | The same authorized lineage as the HTTP read, with optional `through` and `maximum_hops`. Core also checks that the complete incoming memory key matches the exact version. |
| `inspect_evidence` with a `memory` reference and the `memory_diff` section | The same comparison as `POST /v1/memory-versions/diff`. Supply `against`, explicit `through`, and `maximum_bytes`. Both full MemoryRefs resolve independently in one read-only snapshot. |
| `inspect_evidence` with a `run` reference, `run_id`, and optional `through` | Observed entry, bounded recall and context references, recorded outcome, and the same task coverage and verified context links used by the HTTP run read at that position. Native recall metadata carries exact recall event references. Missing or truncated observations remain explicit. |
| `inspect_evidence` with a `check` reference and exact `check_id` | `kind: check` and the same immutable public result as `GET /v1/checks/{check_id}` in `result`. The preview Analyst relay requires an exact Check grant in addition to any Run grant. |

For a historical task inspection, pass `through` in the run reference, for example `{"reference":{"kind":"run","run_id":"…","through":"42"}}`. An explicitly supplied position must be a canonical string. Null and noncanonical values are invalid MCP tool parameters. A valid position beyond the current Journal boundary returns `invalid_evidence_request`.

The extraction can own a `model_request` attachment under `inputs.request`
for the provider request as submitted. It uses the same chunk manifest and
event authorization as existing recorded content. The resolver uses only
complete, still-available content at the selected check basis. Field
summaries provide the inspection view of individual fragments.

To expand one field through its owning event, provide a section of kind `event_content` with `field`, zero-based `index` and `maximum_bytes`. An oversized chunk returns `content_budget_exceeded`. To read the start of a version's frozen text, use `memory_text` with `maximum_bytes`. It returns a UTF-8 bounded excerpt and a truncation flag. Select from 1 to 8192 bytes. Inspecting metadata and searching omit bodies. An invalid combination of reference and section returns `invalid_evidence_request`. An unknown or inexact reference returns `not_found`. [MCP transport](../crates/memscope-server/src/transport/mcp.rs) · [HTTP and MCP verification](../tests/integration/journal/cases/workbench/mcp.py)

An extraction's content summaries cover inline and attached fields. Read a captured inline field at index `0` through the same event and field authorization as an attached chunk. Use the summary to distinguish available bytes from a captured prefix. A captured empty field is readable as an empty string. A field without recorded content has no readable slot.

## Follow investigation progress

The inbox and exact Finding reads project `investigation` under the existing
Finding grant. An absent value means no prepared investigation is available.
For prepared work, `stage` distinguishes `prepared`, `investigating`,
`hypothesis_ready`, `patch_proposed`, `reviewing_tasks`,
`awaiting_comparison`, `comparing`, `evaluating` and `stopped`.
A stopped investigation carries only enumerated
[reasons](../crates/memscope-protocol/src/finding.rs). Several failed
conditions can coexist. Inconclusive comparisons identify the affected copy
and whether its capture, memory state, affected answer or normal answer could
not be verified. An independent rejection with feedback permits
one new planning round. If that round completes without a recorded proposal,
progress lists the original task review's bounded reasons, then `no_proposal`.
Once a new proposal is recorded, the active round supplies its own stage and
task review. Exact Finding detail includes `repair_attempts` in execution
order. Each row identifies the candidate, verified failures and whether a passed
comparison is available. Text requires explicit owner release and readable
Finding evidence. An inconclusive edited-state check can include a
`state_gap` with the reviewer's selected category and an exact excerpt.
Core releases it only after matching the excerpt to an observed, approved
replacement. The primary diff and any `related_changes` describe one exact
replacement set. Each additional entry carries the source-scoped original
write and its actual before and after text. The independent review's private explanation and
criteria stay in the comparison Journal. The local owner can separately
release the affected answers' `answer_trace` when both requests have exact
comparable capture. Each copy reports the count recalled and the verified
memory slots actually submitted. Core matches a review excerpt to the exact
failed answer. Shared wording marks a phrase present in that answer and one
submitted slot.
`normal_task_use_unverified` means Core could not verify
comparable submitted use of the reviewed record in both normal tasks.
`comparison_use_unverified` covers incomparable affected model requests.
`impact_not_reproduced` means the original answer did not exhibit every
fault tested by the proposal. Overall answer correctness is judged separately.
The two actual answers and the tested edit remain available when their
publication was approved and the copy and request evidence matched.
When the exact replacement qualifies through the state check and both copies
are free of the targeted fault, the accepted comparison is published as
`state_correction_verified`. This scope still requires a correct edited
answer, both normal checks, and comparable requests. The same separate
authority approves the complete tested set and its fresh recheck. When only
related records changed, the original storage Finding stays open.
Only a comparable failure isolated to the edited copy can open one revision
using the same frozen workload. For an affected-answer failure with the
owner's affected-input release, Core can attach companion slots to the
revision's private feedback. It requires the same native identity and body
in a verified submission on both copies and an exact original write and
source tied to the admitted baseline. The feedback offers zero-based
`related_memories` recall positions. MCP reads `repair_companion_memory` or
`repair_companion_source` with one of those positions as `repair_slot`.
Each read or citation resolves again within the current Finding, attempt,
Journal cut and evidence allowance. The slots identify observed inputs
and confer no repair authority.
`execution_timed_out` records a local run
that stopped before online verification. At most one such run may be retried. A published comparison and its repair decision
have their own status. No diagnostic trace, hidden answer, reviewer prompt
or authority to run the proposal is included.

## Verify the contract

The protocol suite validates every JSON batch in the cross-language fixture directory against the current wire shape. Verify historical reads, authorization, late links, and storage behavior on the disposable Journal. [Cross-language observation fixtures](../tests/contracts/)

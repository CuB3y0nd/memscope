# Mem0 capture boundaries

A Mem0 return value and a native write receipt establish different facts. Use the model response, confirmed vector operation, and separate SQLite history when investigating an empty result or a raised error. This page records development preview observations and controls for the pinned configuration. Active read-back and write controls use disposable stores. [Run the native controls](../tests/integration/backends/mem0/README.md)

| Operation | Evidence to verify |
| --- | --- |
| Inferred add | A completed Qdrant write supplies the native ID and exact text. The captured observation carries both, and the named record has an add entry in SQLite. |
| Empty add | A greeting produces a valid extraction with zero records. A one-token budget ends a separate response with `length`. Each call returns no native results, emits no write, and leaves the vector count unchanged. |
| Recall under capture pressure | A full capture queue leaves the results of one scoped native recall intact. The collector reports a gap after delivery resumes. |
| Native update and delete | A native update preserves the ID and scope. Reopen after restarting Qdrant and recall the updated text. After delete and a second restart, the point stays absent and SQLite retains the three operations. |
| Delete with a failed history write | The Qdrant deletion completes. A controlled SQLite write failure then surfaces as the original exception. An independent read finds the native point absent and the previous history intact. |
| Native reset | A reset clears the Qdrant collection and SQLite history and recent messages for both tested scopes. Recall stays empty after reopening and works after a new write. The separate control instance retains its records. When collection deletion fails, the original error reaches the caller, SQLite is already clear, and the old Qdrant point remains. |
| Recent-message retention | The tested SQLite configuration retains at most ten turns per scope, including after reopening. With distinct write times, twelve separate writes retain turns 3–12 in order. One batch shares a timestamp and has no tie-breaker. The test observed turns 1–10 on Mem0 2.2.1 and records the actual survivors without requiring that order. |

Each capture observes an existing call boundary. The read-back operations run only in the test. Evidence remains incomplete when the relevant receipt, model response, or trusted identity is unavailable.

## Mem0 operations and capture coverage

The development preview profile declares `extract`, `write`, and `recall` on synchronous Mem0 OSS 2.2.1. The Backend Adapter owns **Extract** because Mem0 calls the extraction model inside `Memory.add(infer=True)`. The response records what the model returned. Separate Qdrant completion receipts confirm which records Mem0 wrote. The pinned extraction path adds records with new IDs. The adapter also captures the ordered results from the replay's scoped `Memory.search()`. The Execution Hook owns task boundaries and the actual memory sent to the application's answer model. If the application calls a model to extract facts before passing them to Mem0, that model call belongs at an Execution Hook boundary. [Reference profile](../examples/benchmark-agent/memory-profile.json) · [Adapter boundaries](../examples/benchmark-agent/benchmark_agent/memory/store.py) · [Execution Hook boundaries](../examples/benchmark-agent/run.py) · [Mem0 extraction algorithm](https://docs.mem0.ai/migration/oss-v2-to-v3#extraction-single-pass-add-only)

| Additional Mem0 OSS operation | Behavior in 2.2.1 |
| --- | --- |
| `add(infer=False)` | Embeds and stores the supplied non-system messages directly, without fact extraction. `add(memory_type="procedural_memory", agent_id=...)` uses a separate model summarization path. [Pinned add implementation](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L852-L916) |
| `get(memory_id)`, `get_all(filters=..., top_k=...)`, `history(memory_id)` | Read a record by ID, list a bounded set of records under a user, agent, or run filter, or read SQLite changes by ID. All three invoke Mem0 telemetry, which the reference launcher disables. [Pinned record reads](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L1222-L1340) · [Pinned history read](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L1960-L1973) · [Reference launcher](../benchmarks/walkthrough/README.md) |
| `update(memory_id, ...)`, `delete(memory_id)` | Update text, metadata, or expiration in place, or remove one record. Qdrant changes precede SQLite history writes and any applicable entity-index maintenance. [Pinned mutation implementation](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L2052-L2142) |
| `delete_all(user_id=..., agent_id=..., run_id=...)`, `reset()` | Scoped bulk deletion requires at least one ID and deletes records individually, so failure can leave a partial deletion. It records per-record deletion history. Reset clears SQLite history and recent messages first, then recreates the Qdrant collection across all its scopes and attempts to reset the entity store if initialized. [Pinned bulk deletion](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L1904-L1958) · [Pinned reset](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L2144-L2174) · [SQLite reset](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/storage.py#L326-L339) |

The OSS package also provides `AsyncMemory` as a separate client. Its synchronous `Memory.chat()` and `Memory.project.update()` methods raise `NotImplementedError` and `ValueError`, respectively. [Pinned client classes](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L2176-L2200) · [Pinned project methods](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L458-L484)

The isolated native controls exercise raw adds, read-back, update, delete, and reset. Source ingest grants authorize capture. Serve debug queries from the Journal using the read credential. Use an existing, separately approved native export for production snapshots. Qualify the source and its impact before considering it for observation. Run active probes and repair validation on isolated copies. Applying a validated patch requires separate authorization, a quiescent demo instance, and verified native preconditions. [Native controls](../tests/integration/backends/mem0/README.md#run-the-controls) · [Source grants](journal-contract.md#register-capture-sources) · [Observation ADR](adr/0001-observe-at-target-boundaries.md) · [Repair ADR](adr/0003-isolate-experiments-and-authorize-native-repair.md)

## Interpret the recent-message window

Mem0 uses this SQLite window as context for a later extraction in the same native scope. A new batch supplies its own turns to extraction before truncation. The reference replay assigns a distinct native scope to each prepared session, writes that session once, and answers through a vector search. This retention limit can affect a Target that adds turns to the same scope more than once. Use a same-scope native control to investigate that path. Treat the window as partial evidence when a turn is absent. [Reference ingestion and recall](../examples/benchmark-agent/benchmark_agent/memory/store.py) · [Native retention check](../tests/integration/backends/mem0/suite/native/retention.py)

Mem0 2.2.1 sets the window size in its SQLite eviction and extraction code. Configure the Target's own context policy independently when the application supplies more history. A larger model context or a larger vector search result limit addresses a different boundary. [Pinned Mem0 configuration](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/configs/base.py#L29-L57) · [Mem0 batch retention issue](https://github.com/mem0ai/mem0/issues/5661)

In the Workbench, select **Browse activity** and open a **Memory extraction** observation. The captured inputs identify the new messages, recent conversation, and existing memories available at the model client boundary. The response shows what the extractor returned. Verified write references resolve the historical versions associated with the operation. Use the captured inputs to distinguish missing recent context from a fact supplied by a prior memory. A field marked unavailable cannot support that distinction. [Journal operation contract](journal-contract.md#observation-fields)

## Real observations in the Journal

The implemented HaluMem development replay ingests the allowed source sessions through Mem0, Qdrant, and the pinned local Qwen models. Inspect the recorded extraction, ordered recall, actual model request, and task result to locate the earliest evidenced difference from an independent expectation. [Replay a case](../examples/benchmark-agent/README.md) · [Verified runs and limits](development.md#verified-local-development)

The Journal smoke test delivered a recall before its capture event and showed an unresolved slot until the capture arrived. Repeating an identical batch preserved the original positions. Reusing an event ID with different evidence rejected the whole batch. After a later version arrived, the earlier reference still returned its original text and write event. The test also checked separate read and ingest credentials and lookup under the wrong source. [Journal smoke test](../tests/integration/journal/cases/capture/observations.py)

The Target reports incomplete Journal delivery after the task finishes if evidence cannot be sent. The collector test verifies a byte-for-byte retry after a lost response and a reported gap after its in-process queue fills. The native control verifies that a full queue still allows one scoped recall to return its records. [Collector tests](../python/sdk/tests/capture/test_delivery.py)

### Check delivery during a continued conversation

Run the controlled continued-session check from the repository root with the pinned local llama.cpp models available and Docker running.

```sh
./scripts/check journal --continued-delivery
```

The check sends three successive adds in one native session. A loopback relay refuses all attempts to deliver the first confirmed write before the final add. Each add follows Mem0's native extraction behavior, which may produce no writes. Compare the normal and failure runs. Check that the Journal records a gap scoped to the affected session, later extraction remains readable, and the original task completes. The paired control tests delivery behavior separately from benchmark evaluation. [Set up llama.cpp](../benchmarks/walkthrough/README.md#start) · [Journal contract](journal-contract.md#observation-fields)

The replay records confirmed writes and actual recalls through its Backend Adapter source. A separate Execution Hook source records model context and the task result. The Inspector shows available model request evidence from the Journal. The single-record deletion observer uses the existing Qdrant completion receipt. If SQLite history fails afterward, the confirmed vector deletion remains usable evidence and the original exception reaches the caller.

Open a **Deletion recorded** observation under **Traces** → **Memory activity**. The Journal's deletion history links retained versions with the same recorded native identity. Historical references continue to resolve the observed text after a later update or confirmed deletion while the evidence remains authorized and retained. Native ordering remains unknown when the Journal has no ordering evidence. [Deletion history contract](journal-contract.md#journal-api)

The pinned integration observes a confirmed same-ID update at Qdrant's completed upsert. The Journal stores the resulting text as a new immutable write observation. When the receipt is missing or only acknowledges a pending write, the observer reports a gap and forwards the native error or result. Recall records the actual ordered hits with their identities and text. Exact recall-to-write links remain unresolved until the adapter can prove the actual Qdrant revision and collection lifecycle. A native metadata update can advance the revision while leaving the ID, text, and captured timestamps equal. [Native capture control](../tests/integration/backends/mem0/suite/observations/capture.py) · [Write observer](../python/sdk/src/memscope/instrumentation/mem0/receipts.py)

The pinned Mem0 2.2.1 and Qdrant 1.20.3 retrieval control compares the
original scored response with the completed write receipt. The response
already contains the point revision before Mem0 projects the public hit.
An independent client then recreates the collection under the same name
and inserts the saved point. Qdrant returns the original completion ID and
an identical scored point, including the revision and payload. Both
searches make one native query. Binding either hit to an observed write
requires a verified collection incarnation in addition to the point
revision. An ordinary SDK registration lacks that guarantee. In a
[protected Runner copy](runner-isolation.md#qualify-exact-recall-inside-a-protected-native-copy),
the SDK receives a qualified lifetime from its deployment grant. It
observes the original scored results and resolves only a unique point ID
and matching body after Mem0 ranks the hits. Core verifies the submitted
revision against the recorded commit. No extra search or point read is
performed. [Retrieval lifecycle control](../tests/integration/backends/mem0/README.md#qualify-retrieval-identity-across-a-native-lifetime-change) · [Isolated write registration](journal-contract.md#register-an-isolated-native-write-scope)

## Trace the recorded model answer

The replay records the selected text at the native OpenAI Chat Completions request boundary and links it to the exact recall slot. It records the structured answer separately. In the workbench, the model context and the result each open their own source event. The Journal serves both events from its stored evidence.

The preview v1 batch carries observations and capture-gap reports as separate records. Open a task under **Traces** → **Tasks** to see its start, context and result. **Memory activity** shows backend operations. Open a snapshot from the evidence that cites it or select one for a state check. Coverage queries read the retained gap reports. The preview stores the recorded result as Target-owned evidence. Recreate a disposable development database if it predates the current initial migration. [Journal API and event fields](journal-contract.md)

With a fixed HaluMem question and three requested candidates, the
first-hit and ranked-budget replays returned the same three memory texts
in the same order. The Journal verified one and three submitted
fragments respectively. Both local answers reported that the job title
was unavailable. The extra fragments added background about the person
without establishing the requested fact. This two-run control measures
context assembly. It provides no general answer-quality estimate.

The Journal smoke test resolved a recall that arrived after the context event. Claims with a different session, native ID, slot, or text stayed unverified. A duplicate recall slot with a missing version retained only its recall link.

The inspector reports missing request or result evidence separately. The recorded model answer establishes what the model returned. The benchmark evaluator supplies the separate reference answer. [Inspect a replay](../benchmarks/walkthrough/README.md#follow-the-evidence)

The version Inspector uses verified links to find recorded uses in reverse. In the Journal smoke test, a context event appeared under the old version only after the matching recall arrived. A later version with the same native ID and text had an empty use list. The query kept the 100 newest uses in Journal order and listed a retried event once. [Journal API](journal-contract.md#journal-api)

The version-use query can continue at a fixed Journal position. It checks the version, context, and recall against that position. Tests appended a new use and delivered a late recall between pages. Both became visible after refresh. The original continuation returned only the rest of its original history. The HTTP suite verifies the boundary across 105 distinct uses. [Version use tests](../tests/integration/journal/cases/memory/version_uses.py)

The event query also preserves its initial Journal boundary between pages. The test delivered a memory version after the first page. A recall on the older page kept its unresolved slots through the original continuation, then linked those slots after refresh. The HTTP suite verifies that paginating 107 events preserves order and returns each event once. [Event paging tests](../tests/integration/journal/cases/workbench/timeline.py) · [Journal API](journal-contract.md#journal-api)

## Verify an offline rebuild

Run the rebuild check from the repository root using Docker Compose and the repository's Rust toolchain.

```sh
./scripts/check journal
```

The Journal suite starts a disposable PostgreSQL instance on an assigned loopback port. Its offline rebuild test discards the version and recall projections and the two context views inside the test database. It replays the retained mutations and recall evidence and recreates both relationship views. The test compares the original events, Journal position, versions, recall order, and verified uses after two rebuilds. It also checks that reopening the Journal rejects a continuation issued before maintenance.

The rebuild test uses the shared contract fixtures and compares the retained evidence and query results after each rebuild. [PostgreSQL rebuild test](../crates/memscope-core/tests/journal/rebuild.rs)

## Check uncertain current state

Benchmark session order describes when the Target receives the source conversation. Native write order describes when the backend commits changes to a particular record. The Journal's receipt order tells you when MemScope learned about each change. Use the recorded recall and context links to establish which version a task actually saw. [Current-state fields](journal-contract.md#journal-api)

The preview browser displays **Unknown** when the Journal lacks sufficient native evidence. A verified native snapshot can establish state as of its capture boundary. To advance that state, verify later commits within the same backend scope and lifecycle and account for gaps. The Journal tests send two versions in both arrival orders, verify each by its exact ID, and preserve the uncertainty after rebuilding. [Immutable history ADR](adr/0002-store-immutable-observed-history.md) · [Current-state tests](../tests/integration/journal/cases/memory/observed_head.py)

Use `./scripts/check mem0` to compare Qdrant's completed operation IDs with a point's versions in a disposable single-shard, single-replica collection. The point versions returned by the scored queries match the create and update operation IDs. The updated version survives a Qdrant restart. The unscored request returns zero for both versions in this configuration. The completed delete receipt follows the update and native readback confirms the point is absent. This verifies an ordering signal for the tested Qdrant scope. SQLite history has its own commit boundary. The Journal can display an approved snapshot as of its capture time. Advancing that baseline requires comparable native ordering evidence, which the preview does not ingest from these controls. [Native control reports](../tests/integration/backends/mem0/README.md#run-the-controls) · [Qdrant write API](https://api.qdrant.tech/master/api-reference/points/upsert-points)

## Verify a direct version transition

The native update control observes the existing Qdrant retrieve and completed upsert during a real Mem0 update. On a disposable collection with one writer, the observed pre-state, completed receipt, and independent point readback establish a direct transition for the tested record. The retrieve response carries point identity and content. The control gets the point revision separately from a scored query on the disposable instance. [Native update evidence](../tests/integration/backends/mem0/suite/native/update_evidence.py) · [Qdrant retrieve response](https://api.qdrant.tech/api-reference/points/get-points)

In the interleaved control, one Mem0 instance reads the original value. A second instance commits an intermediate value to the same point before the first completes its upsert. The final SQLite history row still reports the original value in `old_memory`. The independently read point and completed receipts establish that the intervening value immediately preceded the final write. Use a verified writer boundary or equivalent native commit evidence before projecting a direct version relation. The local Journal preview keeps each confirmed write separately. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

On a Journal registered for the isolated single writer, the qualified control sends both Mem0 commits using the SDK. The updated version offers **View previous version** after Core verifies the link. The original read and the completed write establish this transition within the approved lifecycle. The current-state panel continues to use its own evidence. [Register the scope](journal-contract.md#register-an-isolated-native-write-scope) · [Native SDK control](../tests/integration/backends/mem0/suite/native/update_evidence.py)

The adapter marks a completed additive operation as a creation only when
its observed native write path is unambiguous. Mem0 can retry individual
points after a failed batch. A successful fallback preserves the new
receipt, while any earlier uncertain attempt leaves creation unverified.

## Verify a paired native snapshot

The existing storage feasibility check captures a Qdrant collection snapshot and a SQLite backup while the only writer is idle. The restored copy retains the exact point and vector, SQLite history, and recent messages from that boundary. It can recall the earlier version and accept an independent write. The source retains its later state, and both saved files retain their original checksums. Pairing the same vector snapshot with the later SQLite history produces a readback mismatch. [Native snapshot check](../tests/integration/backends/mem0/suite/snapshots/verification.py) · [Qdrant snapshots](https://qdrant.tech/documentation/snapshots/)

The restored point retains its original version number. Subsequent writes belong to the restored collection's own history. Deleting and recreating the original collection under the same name can also reuse a native position. Treat the collection lifecycle as part of an ordering source's scope. Qualifying a restore in a single-writer test leaves verification of baseline coverage and lifecycle identity to the adapter before the Journal can advance its current-state projection. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

### Choose a capture boundary

Observation starts when the registered hooks are attached and continues at existing Target operations. A snapshot is a separate administrative observation. An approved existing export can establish previously stored state at onboarding or reconcile a gap. For a benchmark experiment, take a separately qualified read-only native baseline after ingesting the permitted history prefix and before the task. Restore each matching attempt independently.

For Mem0, wait for both Qdrant and SQLite to reach the same verified quiescent boundary and validate the pair by restoring it. The preview administrative import accepts a verified positive record or a complete, bounded inventory attached to an observed task entry. The approved readback and the cold native artifact serve different roles. The artifact includes the complete native storage and registered task state. Runner creates independent writable copies using copy-on-write where verified and byte copy otherwise. If a consistent scope cannot be observed within the approved budget, preserve the missing evidence status. [Local snapshot contract](journal-contract.md#import-a-verified-snapshot) · [SQLite Online Backup API](https://www.sqlite.org/backup.html)

## Verify an MCP read

Run `./scripts/check journal` to compare an exact historical lookup over HTTP and MCP. The suite stores two versions of the same native memory in a disposable Journal. It checks that both transports return the earlier version and its original capture event, then compares observations and versions before and after the MCP calls.

The local server uses the official Rust MCP SDK for Streamable HTTP. It verifies the Workbench credential for trusted local discovery and tool calls, checks the request origin when present, and limits request size. The tool resolves evidence through the same Core method as the HTTP exact-version endpoint. Demo credentials are scoped to the single local Journal. [MCP Rust SDK](https://github.com/modelcontextprotocol/rust-sdk)

The replay launcher creates a distinct Journal database for each run and registers its Backend Adapter and Execution Hook separately. The Workbench Inspector displays captured structured output. Policy evaluation belongs to independently approved registered checks. [Source registration](journal-contract.md#register-capture-sources) · [Independent check design](architecture.md#diagnose-with-independent-evidence)

## Remaining capture qualification

Verify each registered Backend Adapter and Execution Hook against the actual calls it observes. Compare native calls, arguments, outcomes and state with and without capture. Exercise multiple searches and model requests in one task, source-local coverage after a lost acknowledgement, delayed evidence and partial native commits. Keep native ordering and business validity separate from the Journal's receipt order. The paired Qdrant/SQLite backup and the single-record import describe their measured scope. Release snapshot checks require an approved, immutable consistency boundary and full evidence for the specific scope being checked. [Observation contract](architecture.md#capture-evidence-during-existing-target-operations) · [Release gates](roadmap.md#release-criteria)

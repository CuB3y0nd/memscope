# Memory IR and Journal audit

A useful field must let someone distinguish two plausible histories, reproduce a decision, or protect an operation. A field can earn its place without appearing on the screen. The [research review](research/memory-evidence.md) explains the fault cases behind these decisions. The [Journal contract](journal-contract.md) defines what a deployment accepts today.

For an application that supplies only ordinary dialogue, begin with the
[evidence selection study](research/relation-selection.md). Resolve the
actual operation before interpreting its content. The source reader
provides one conversation field. Preserve it intact unless an existing
boundary can also verify the mapping of individual turns into that field.

## Decisions by owner

| Question | Owner | Operator experience |
| --- | --- | --- |
| Is this a retry, a conflict, an authorized source, the same native lifetime, an intact attachment or a valid historical link? | Core verifies the invariant on every path. An adapter can supply observations within a qualified scope. | No bypass switch. Show the result, the relevant evidence and a specific gap when it changes the conclusion. Keep internal IDs and digests out of default summaries. |
| Was a particular use required, permitted or forbidden at that time? | An independent authority supplies applicable facts and requirements. Core can compare typed identities, times or values when the inputs support it. | Configure the approved source, task or memory scope, effective interval, obligation, exceptions and trigger where supported. A different organization can reasonably require a different result for the same history. |
| Does a sentence preserve uncertainty or refer to the same person? | An independent review evaluates meaning against the approved question and evidence. | Choose a question and eligible evidence kinds. Show the compared passages, reason and uncertainty. Preserve their original locations. |
| What should the Analyst investigate and when? | Operators select the trigger and starting evidence. Core limits access, work, retries and cost. | Show what will be sent and the specific missing relation. Follow one verified link for a named gap. No arbitrary recent-history window. |
| Did memory change behavior or would a repair help? | Independent evaluation of matched isolated executions. | Show the changed record, original problem, normal control, actual results and remaining uncertainty. Approval for a native edit is separate. |

These are design decisions. Only the [registered check settings](adr/0008-configure-registered-checks.md) and [investigation controls](adr/0009-minimize-analyst-evidence.md) identified in the current contract are executable. A check can register work without running a model. Do not let a check redefine identity, evidence coverage, read access, retention, or what a native receipt proves.

## Field inventory

The inventory groups fields only where they share a producer, consumer and reason to exist. The initial scope is the [observation envelope](../crates/memscope-protocol/src/observation/mod.rs), [content](../crates/memscope-protocol/src/evidence/content.rs), [coverage](../crates/memscope-protocol/src/coverage.rs) and [snapshot](../crates/memscope-protocol/src/evidence/snapshot.rs) contracts. Check inputs, review judgments, job traces, experiments and billing remain outside observations.

| Producer and fields | Decision and consumer | Disposition |
| --- | --- | --- |
| SDK batch version, events, contents, gaps | Ingest validates one contract, atomic events and manifests, separately retriable chunks and gaps. | Keep one development version. Never interpret old fields implicitly. |
| Registered source and grant, adapter, version, configuration, observation capabilities | Ingest and SDK startup agree on authority and tested semantics. Registration alone cannot prove any individual fact. | Keep deployment qualification once per source. Keep credentials out of observations. |
| Event ID, producer ID, epoch, optional sequence | Retry identity, stream order and loss reconciliation. Two processes can issue the same sequence. | Keep all four. A missing sequence cannot establish order. |
| Session, Run, operation and invocation IDs | Group turns, task attempts, a native call with several effects, and individual model submissions respectively. | Keep. A shared operation or Run cannot by itself establish derivation or causation. |
| Task entry input, authenticated issuer, subject, method | Establish what was asked and which identity the approved entry observed. | Keep optional. Text, native filters and authentication have different authority. Defer historical access checks until the actual reader, resource lifetime and independent permission at access are verified. |
| Business instant or date, timezone and exact field references | Core verifies the claim against the authorized entry. A calendar date has no implied midnight or zone. | Keep precision and basis. Effective intervals belong with independent facts. Never infer expiry from record age. |
| Operation name, inputs, status, output | Distinguish extraction from a tool call and a failed enclosing memory operation from committed writes or deletes. | Keep actions, tool names, arguments, responses and failure separately. Do not invent one status for partial success. |
| Extraction new messages, recent messages, existing memories, actual request, response | Inspector can show available authorized fragments. Only a qualified request proves the full set of extraction operands. The returned candidates can differ from committed records. | Keep independent partial coverage. Derive typed ordered input slots once for all checks and excerpts. Only replace duplicated fragments with references after proving byte equality, access and retention equivalence for each source. |
| Mutation kind, native ID, text, observed version and capture event | Event detail, version history, search and repair evidence must distinguish a delete from a released body, an identical rewrite and a snapshot from a commit. | Keep explicit write/delete and immutable version. Derive an update only from a proven predecessor. No global correctness flag. |
| Extraction event reference on a write | Resolve the exact source, producer, epoch, earlier sequence, operation, session, Run and successful extraction before reading inputs. | Keep. The reference binds one extraction call. It does not identify the sentence responsible for each output. |
| Native creation and update times, write scope, lifetime, position, predecessor event, position and pre-state | Version inspection and direct transitions distinguish an actual previous observation from receipt order, concurrent changes and reused IDs. | Keep comparable receipts optional. Never use timestamps or equal text as version keys. An earlier receipt alone does not prove adjacency. |
| Snapshot record or inventory, members, scope, lifetime, capture time, through position and event, artifact names, sizes and digests | Operator import proves a bounded readback. A complete empty inventory differs from a missing observation. | Keep. Reuse generic artifact descriptors. File integrity and native completeness require separate checks. Runner restore uses its own cold baseline. |
| Retrieval query, ordered hits, native IDs and actual returned text | Run, timeline and context queries preserve duplicates, order and the native response even without an exact version. | Keep. Derive rank from position. Defer similarity scores until a qualified backend comparison needs a named scale and method. |
| Recall hit's claimed write event ID | A copied ID can survive a metadata-only edit. Ordinary Mem0 has no such authoritative pointer. | Remove. Resolve an optional native revision against qualified writes from the same source, record and lifetime. Preserve the slot on missing proof. |
| Model request, response, submitted fragments, ordered origins with source, event, position and native ID, mapping coverage | Context inspection checks the Run, session and each slot. Exact exposure requires the real submission. Negative conclusions require exhaustive coverage of the relevant decision. | Keep. A positive occurrence, a complete mapping, a terminal return and behavioral influence are four different claims. |
| Terminal outcome and optional application output | A tool loop, rewrite, exception or cancellation can separate the last model response from the task result. | Keep both fields. Defer a decision link until the actual return path is qualified. |
| Content field, owner, length, digest, chunk count, index, bytes, source completeness and verification | Content reads and retries check membership, integrity and authorization. A verified prefix can still be incomplete. | Keep distinct capture statuses. A body release preserves already verified links only under continuing structural access. No reconstruction from a different owner. |
| Gap ID, producer stream, sequence interval, reason and optional Run/session | Reconcile attempts and filter gaps to the question. An unconfirmed receipt can coexist with a committed event. | Keep. An empty gap list does not establish a complete tail. |
| Journal position, receipt time, read cut, generated columns, cursors, version and lookup indexes | Historical queries, paging and bounded workers require consistent visibility, stable references and local lookups. | Keep read projections rebuildable from source observations and permitted retention records. Avoid indexing copied recall bodies for version joins. |
| Compiler-only event kinds, actor roles, broad metadata, scores and derived projections | The comparison compiler recognizes more names than capture or runtime evaluation supplies. | Isolate the vocabulary with the compiler, then delete with its remaining consumers. Never advertise it as SDK evidence. |

The structured key alternatives in [historical references](../crates/memscope-protocol/src/evidence/reference.rs) describe possible native identities. The current local path resolves only opaque IDs with a registered source. Retain reference semantics for inspection. Defer ingestion of other key shapes until an adapter can verify their namespace and reuse. A storage scope lifetime and a per-record generation answer different questions.

## How to identify the returned version

In Mem0 the public search result loses a useful field. The native vector query has already returned a scored point with a revision. The SDK can observe that original response and later match a returned hit by its unique native ID and identical body even if Mem0 changes the order. When several candidate lists or repeated point identities leave the mapping ambiguous, the SDK omits the revision. Core verifies the revision. The SDK cannot nominate a Journal write.

| Candidate | What it establishes | Decision |
| --- | --- | --- |
| Latest Journal write, nearest timestamp or caller-supplied event ID | A nearby or named observation | Reject. Delivery can be late and producers can name a different write. |
| Native ID plus text, time or a content digest | Equal visible content under that key | Reject as identity. A metadata-only edit kept all these values and changed the native revision. |
| Fetch the current record after search | A separate, later observation | Reject on the live path. It adds an operation and can race another commit. Keep explicit readback for isolated state controls. |
| Insert a MemScope tag into native data | A marker added by the debugger | Reject. It changes the Target's writes and later readers can copy it. |
| Native revision alone | A backend-local value | Reject across unverified lifetimes. The same point, revision and payload returned after recreating a collection under the same name. |
| Original native revision plus a qualified lifetime and commit | A comparable position of one record in one store | Use only where the deployment can enforce the binding and the adapter observes both native operations. Keep the query slot in every other case. |

The qualified control uses one protected single-shard, single-replica Qdrant 1.20.3 copy with Mem0 OSS 2.2.1. The server's [local write implementation](https://github.com/qdrant/qdrant/blob/v1.20.3/lib/collection/src/shards/local_shard/shard_ops.rs) and [scored-point type](https://github.com/qdrant/qdrant/blob/v1.20.3/lib/segment/src/types.rs) motivate the comparison. Confirm it empirically in the tested configuration. Different shards, replication semantics, an embedded client or an opaque backend revision need separate qualification. A trusted owner provisions the lifetime, protects the service and the SDK's source credential, and allocates a fresh lifetime and Journal on replacement. A declaration cannot prevent an administrator from replacing a store. A source credential identifies the witness. It cannot detect a compromised adapter inventing both receipts. Disable this capability when continuity or the observation boundary cannot be guaranteed.

| Read | Minimum evidence | Missing or contradictory proof |
| --- | --- | --- |
| Search result | Actual search observation and original slot | An observed empty list differs from a missing search. Keep repeated slots. |
| Historical write | Qualified source, registered scope and lifetime, same native ID and revision, completed write, consistent retained body and both observations inside the cut | Preserve the returned text and leave the version unresolved. A previously verified link can outlive a released body. |
| Submitted fragment | Exact Run and session, actual request, verified origin, retrieval event, slot and native ID | Preserve the fragment and other origins independently. |
| Exposure of a reviewed write | Public current Finding on that version, complete qualified assembly, one exact origin and one unambiguous occurrence in the actual message text | Retain the observations without publishing an exposure signal. A model name, duplicate or overlapping occurrence cannot satisfy it. |
| Effect on the answer | Matched independent executions, applicable checks and adequate controls | Leave influence unresolved even if the use is known. |

Only reported revisions enter the receipt index. It stores the source and native key, position, event position and slot. For qualified sources a second index records distinct native keys and known revisions per model request. If a request arrives first, it retains a candidate with an unknown revision. A later recall can resolve it on a fresh read without rewriting the original request. The [page query](../crates/memscope-core/src/evidence/uses/page.sql) merges the two streams in request order and counts each submission once. Both indexes locate candidates only. Each read checks the original records, historical boundary and committed version.

The [rebuild control](../crates/memscope-core/tests/journal/rebuild.rs) reconstructs the indexes from retained observations. The [protected Runner control](runner-isolation.md#qualify-exact-recall-inside-a-protected-native-copy) and [lifetime counterexample](../tests/integration/backends/mem0/README.md#qualify-retrieval-identity-across-a-native-lifetime-change) distinguish the positive case from an unsafe equality shortcut.

## Model attribution

Keep model identity at the operation that used it. Model choice can explain differences between comparable runs. Neither the name nor a changed model alone proves a memory fault. [OpenTelemetry's GenAI span conventions](https://github.com/open-telemetry/semantic-conventions/blob/v1.37.0/docs/gen-ai/gen-ai-spans.md) distinguish the requested and reported names. [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) allows a serving alias independent of the file.

| Evidence | What it establishes | Decision |
| --- | --- | --- |
| Application default or task result | A configured choice or end-of-task report | Never fill in a missing per-call model from it. A task can use several models. |
| Original extraction request or submitted chat request | The designation requested at that boundary | Keep it with the corresponding call. An [SDK control](../python/sdk/tests/instrumentation) submits two different names to one endpoint that returns the same name. Both original requests retain their own names. |
| Provider response | The name returned for a particular call, when available | Preserve the authorized response. A returned alias alone cannot establish the exact serving artifact. Do not overwrite the request or add a speculative resolved-version field. |
| Pinned model file, role, quantization and serving configuration | The local workload can reproduce its chosen artifacts. The [inventory check](../examples/benchmark-agent/benchmark_agent/model/inventory.py) validates the running router's arguments and checks the configured model files against the [model profile](../examples/benchmark-agent/model-profile.json) before any workload. | Keep artifact digests, embedding dimensions and settings with the workload. Claim an exact serving version for an invocation only with evidence binding that request to the verified deployment and routing decision. Otherwise leave it unknown. |

Inspect the extraction model for a distorted write, the embedding and retrieval profile for a missing hit, and the answer model for an incorrect response to a correct submission. Keep these details available on demand. Copying all three into each memory or each Analyst prompt would add bytes without strengthening any link. Hold the model profile fixed for a memory intervention. To investigate a model effect, hold the task and evidence fixed and change one model role at a time.

## Read cost and write overhead

Run `./scripts/check journal --profile-uses` for a disposable PostgreSQL control of the [actual page query](../crates/memscope-core/src/evidence/uses/page.sql). The [synthetic load](../tests/integration/journal/scale/uses.sql) inserts 10,000 versions of one key, 10,000 searches and 10,000 contexts. One distribution repeatedly returns the first version. The other returns each version once. The page fetches up to 21 rows including the cursor lookahead. Inspect the rows, planning time, execution time, and relation sizes separately.

On one local PostgreSQL 19 run, the popular version returned 21 rows in 1.13 ms with a custom plan and 0.98 ms with a generic plan. The sparse version returned one row in 0.71 and 0.59 ms. Planning took 22–37 ms separately. The two projections and their indexes occupied 1.49 MB for the receipts and 1.16 MB for context lookups with short synthetic keys. In a separate disposable comparison the bulk context insert took 363 ms without the context projection and 1,205 ms with it, about 84 microseconds of additional database work per context.

These are database measurements under controlled conditions. They exclude the SDK queue, network, HTTP reads, authorization and concurrency. Requests that arrive ahead of their recalls share the unresolved candidate range. A large backlog for one key can still make a historical read expensive. Measure delayed delivery, long keys, many origins, lock contention and tail latency before sizing a deployment.

## Repeatable checks

| Command or control | What to verify |
| --- | --- |
| [Pinned HaluMem replay](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/examples/benchmark-agent/README.md#run-a-case) | Inspect the three actual extraction requests and each committed output. On an isolated replay, submit the request manifests, register the checks before delivering any chunks, then deliver the chunks in reverse order and register fresh checks. In the observed run all 14 writes were inconclusive before delivery. All 14 later had their own claim and six ordered inputs ready for review. No semantic verdict follows from that readiness. |
| `./scripts/check mem0` | Compare the native response before and after a metadata edit, lost receipt, reinsertion and collection recreation. Check that continuous ingestion with observations preserves the requests and returned writes in the control. |
| `./scripts/check journal` | Exercise late writes, fixed cuts, retries, scope conflicts, missing bodies, verified predecessor and snapshot boundaries, identical bodies, ambiguous origins and private Findings. |
| `./scripts/check runner --protected-recall` | Check the positive and metadata-only cases through actual SDK registration, one native query per search, original slot mapping and authorized Journal reads in both directions. |
| `./scripts/check journal --profile-uses` | Inspect lookup cost separately for popular and sparse versions of the same identity. Use disposable data only. |
| `./scripts/check browser` | Follow the resolved version and inspect the unverified slot in the same recording. Follow a reviewed Finding to its exact model input only when the evidence qualifies. |

## Missing evidence and acceptance

| Family | Prove mechanically first | Remaining work and counterexample |
| --- | --- | --- |
| Integrity | Trace a committed write to a qualified request, original roles and ordered input slots. Reject a sibling write's explanation. | A faithful subset can omit a required fact. Require an independent obligation and complete applicable state for omission. For synthesis, qualify a per-output map before claiming a particular input generated it. |
| Evolution | Resolve a verified predecessor and a positive readback or complete inventory at its own cut. Keep the prior evidence after deletion. | Add qualified single-record negative readback and explicit multi-input transitions only with native proof. Test a later recreation, a concurrent write and an intervening gap. Do not carry a snapshot forward across unseen changes. |
| Utilization | Distinguish returned slots, actual model submissions and the independently reviewed version. A later receipt can resolve a reference only at a later knowledge cut. | Verify a qualified invocation-to-result route under retries and multiple calls. Compare the same valid memory in an appropriate task and a restricted task. Exposure alone cannot establish influence. |
| Drift | Record the task outcome and later write separately. | Capture an exact result-to-ingestion link at the real transfer, followed by verified later use. Test repeated feedback against matched independent copies without feedback. Identical text, a shared session or a trend alone is insufficient. |

Measure check registrations, resolved claims, gaps, reviewer requests, retries, bytes, tokens and elapsed time separately. Compare on the same unseen histories at comparable detection quality and equal budgets. Report a warning as early only if the independently confirmed result was visible before the first relevant submission under sufficient coverage. Never block the Target to improve that measure.

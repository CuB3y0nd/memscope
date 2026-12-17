# Development status and acceptance

This page records what the development preview has verified and what remains for release. A local replay can create real Mem0 observations in PostgreSQL and show them in the preview browser UI. Each result applies to its recorded workload and configuration. [Architecture](architecture.md) · [Preview Journal API](journal-contract.md) · [Release criteria](roadmap.md#release-criteria) · [Benchmark evaluation](benchmark-evaluation.md)

## Verified local development

- The registered Memory integrity profile was configured in Workbench and enabled for future memory writes on a fresh Journal. A replay of two authentic committed Mem0 writes from the pinned HaluMem vacation history automatically queued two checks under the same operator question. Independent review confirmed that the vacation write strengthened tentative intent and accepted the wardrobe write that preserved it. Chromium verified the resulting Finding, the exact quoted explanation, and the extraction disclosures. The replay used captured native evidence and involved no provider dispatch. [Registered checks](journal-contract.md#check-whether-a-write-preserves-its-source)
- A native snapshot control verified exact scoped after-state and retained uncertainty when proof was inadequate. Two isolated Mem0 restores through the ordinary Benchmark Agent verified ordered recall, actual submitted context, the terminal result, and peer-access denial. The frozen vacation comparison plan separately verified its common baseline, exact replacement receipt, affected question and independent normal control. [Native evidence](mem0-capture.md) · [Runner acceptance](runner-isolation.md)
- The pinned public HaluMem case runs through the Benchmark Agent with native OpenAI Agents SDK and the three pinned local GGUF files. The Journal connects the submitted text to its actual Mem0 recall slot and records the completed task. Tests verify fresh SQLite sessions for independent questions and preserved conversation state for continuing tasks. [Run the Benchmark Agent](../examples/benchmark-agent/README.md)
- The offline Analyst transport read authorized evidence at a pinned Journal position, denied sibling access, and removed its temporary runtime. Credentialed turns, provider egress, and persistent recovery still have their own gates. [Offline Analyst preflight](analyst-runtime.md)
- A disposable PostgreSQL control registered one known-memory-use signal for an independently reviewed write. A late recall resolved the exact witness. Duplicate delivery, another use of the same version, ambiguous origins, unidentified versions, and private checks produced no extra signal. The signal records exposure evidence for investigation admission. [Known memory use](analyst-runtime.md#qualify-a-known-memory-use)
- A fresh run of the pinned HaluMem development manifest recorded 14 Mem0 writes, three native recall hits, one mapped fragment in the submitted model request, and a completed task. All three hits lacked an exact write-version reference. The run qualifies the observed use of a recall slot and leaves version attribution open. [Reproduce the replay](../examples/benchmark-agent/README.md#run-a-case)
- The Workbench exposes a qualified model request on a current Finding through the operator's read grant. A PostgreSQL control verified positive readback, notification after admission, and loss of access after release of the request attachment. The browser control followed the link at its saved evidence cut after a change notice. The HaluMem preview displayed the unverified-use state on desktop and narrow screens. [Finding evidence reads](journal-contract.md#journal-api)
- A cold-restored single-shard Qdrant control matched an original Mem0 recall's scored point revision to its completed write receipt. The authenticated guest could write and search. Its collection creation and deletion requests returned 403. Fixed embeddings isolate the native permission and revision check. [Protected Runner recall](runner-isolation.md#qualify-exact-recall-inside-a-protected-native-copy)
- The cold-storage control restored one quiescent real Mem0 state into independent writable copies. Reflink and ordinary copy both preserved native identity, recall, and SQLite history. The copies accepted distinct updates without changing the sealed baseline. The control used fixed embeddings for the filesystem and storage qualification. [Cold-copy procedure](runner-isolation.md#check-cold-native-storage)
- Controlled Journal checks cover exact authorization, immutable versions, retries, conflicting payloads, late links, fixed pagination, receipt uncertainty, and offline reconstruction. The read-only reconciliation check compares a claimed producer prefix with actual events at a fixed Journal boundary. Verified stream completeness still requires a trusted execution identity and expected source list. [Coverage and reconciliation](journal-contract.md#report-capture-coverage)
- Native controls with the pinned Mem0, Qdrant, and SQLite profile cover scope filters, extraction limits, update and delete boundaries, post-restart state, ordered recall, and independent vector and SQLite outcomes. Evidence from one writer does not establish ordering for concurrent writers. [Native controls](mem0-capture.md)
- The pinned STALE preparation retained a 31-session development prefix, original message order and time, and separate independent evaluation inputs for two probes. The publisher's 50-session condition has a separate identity. [STALE preparation](../benchmarks/README.md#prepare-the-stale-development-workload)

### Earlier benchmark evidence

Earlier HaluMem and STALE runs verified memory and Journal boundaries under the implementation and effective prompts used for those runs. In the HaluMem development case, a reviewed write contained the expected job information, the three captured recall slots lacked that information, and the Target abstained. The prior review did not establish that this retrieval was required to supply the information or that the complete decision input lacked it. The STALE development attempts retained evidence of successful and interrupted ingestion. When both probes completed, their reported recall slots came from the earlier session and the model received the first slot. Captured evidence did not establish enough of the later input to confirm the overall fault attribution. [HaluMem manifest](../benchmarks/manifests/dev-halumem.json) · [STALE manifest](../benchmarks/manifests/dev-stale.json)

The ordinary Python application, unified SDK attachment, tool-free default, and updated time and invocation records define a different execution profile. Earlier Mem0 version links derived from matching text and timestamps have been superseded. A native revision can change while these fields stay equal. The verified HaluMem path now follows the submitted fragment to the original recall slot. Exact recall-to-write attribution remains unresolved. [Benchmark evaluation](benchmark-evaluation.md) · [Native capture](mem0-capture.md)

## Current implementation boundaries

| Area | Implementation and remaining release work |
| --- | --- |
| Observation and Journal | The SDK instruments supported clients and establishes one Task Scope per actual task. A run can carry a verified session and business time evidence. Each observed submitted model request has its own invocation identity. The SDK numbers capture attempts within each producer epoch. Journal coverage reads distinguish reported loss from uncertain delivery at a fixed boundary. Task reads expose only reports attached to the exact run and its session. HTTP and the offline App Server preflight verify the same coverage, including denial of a sibling outside the relay grant. Complete observation coverage, the remaining event variants, multi-Target authorization, native generations and generated cross-language schemas need separate qualification. [Capture coverage](journal-contract.md#report-capture-coverage) |
| Evidence queries | Workbench, HTTP and current MCP queries read the Journal. Task inspection accepts a fixed Journal position for observations, resolved recall links and capture reports. The Workbench exposes this position as a link and attached content for those visible events follows current availability. Event and memory-use collections have one paged HTTP path each. Exact event reads are independent of the page filter. Typed reference expansion, bounded comparison and version history remain in #4, #37 and #39. [Task inspection](journal-contract.md#journal-api) |
| Workbench | Start at an authorized Finding to open its checked observation, approved rule and any published comparison. Approved write recoveries show the native memory diff, the actual answers from both copies, and access to their independent checks. Other comparisons show their retained decisions and evidence gaps. Search memory text, open linked evidence, and pin a run in its browser URL. Task start uses the recorded question or request as the preview. The local Workbench sign-in permits source checks and formatting, drafts, public binding approval and revocation, mode replacement, and checks with explicitly approved independent references. Rules shows the approved source, referenced criteria and actual binding mode. Broader rule coverage reporting, experiment submission and authorized application remain release work. |
| MemSpec and independent evaluation | The static checker validates MemSpec v0.1, including both premise types for fixed entailment. The local evaluator handles exact native recall slots and qualified plain-text task results. A shared CLI and Web workflow prepares and registers Selected checks and accepts owner-reviewed semantic jobs. CLI-approved Continuous checks cover deterministic rules with no independent inputs. Historical authority, full output provenance, and broader Continuous admission remain open. [Selected and Continuous checks](memspec.md#run-a-selected-check) |
| Cold native state | Two independent copies of one stopped Mem0 baseline started the Benchmark Agent and sent identical answer requests through the scoped llama.cpp gateway. The copies used fixture embeddings, denied peer Journal credentials, and preserved the sealed origin. Checkpointing an already active conversation and admitting the optional Sandbox to restored attempts remain open. [Cold copy procedure](runner-isolation.md#check-cold-native-storage) |
| Paired development verification | A real HaluMem experiment ran the same normal task on two independent Mem0 restores. Core retained the approved plan, reconciled each arm's two producer endings, and verified one pre-task state and one normal behavior check per arm. The control reproduced the state violation, the treatment satisfied the state rule, and both normal tasks passed. Formal Worker dispatch, broader coverage qualification, safety regression, and authorized application remain open. [Inspect a retained experiment](runner-isolation.md#read-a-retained-development-experiment) |
| Demo repair approval | A local owner registered a stopped demo restored from the verified family vacation baseline and approved the exact published replacement with an expiry. Workbench updated from waiting to approved and retained that status across reload. The native files remained identical. Applying the change and rechecking fresh observations remain open. [Approval procedure](runner-isolation.md#approve-a-verified-change-for-a-stopped-demo) |
| Original-task behavior | The HaluMem retirement question ran on the same verified control and replacement states. Both completed answers omitted the published retirement status. The provider received identical requests. Native recall contained two retirement hits in each arm, and the application submitted the first, unrelated profile hit. A behavior check in each Journal recorded the unsatisfied answer. The comparison shows how context selection limited the effect of the state correction. [Compare the original task](runner-isolation.md#compare-the-original-task) |
| Sandbox and tool evidence | The Benchmark Agent let Qwen3.5 9B invoke Bash through the isolated gVisor path. The Journal matched the tool reply with the next actual model request, and the task completed with the expected result. Earlier controls verified the Workbench can load attached tool output over 4 KiB by event and part. Freeze and admit the Sandbox runtime and root filesystem with the restored application in #6. [Sandbox qualification](runner-isolation.md#qualify-the-sandbox) |
| Analyst | The isolated Codex transport is in Core. The offline preflight proves restricted Journal access and cleanup. A real authenticated model turn, provider egress, hard accounting and durable recovery remain in #9. [Offline runtime](analyst-runtime.md) |
| External evaluation and release | The structural MemTraceBench graph preflight is evidence for that graph. Original-trace localization, formal cohorts, privacy recovery, non-interference, performance and release claims require their separate acceptance. [Release criteria](roadmap.md#release-criteria) |

Run inspection can verify dates, precise instants, and known timezones from exact fields of the current task's captured input. Verification works across application input shapes. Configuration, other operation inputs, and later resolution of an unavailable basis remain open in the observation contract. [Preview business time](journal-contract.md#observation-fields) · [Observation contract](https://github.com/CuB3y0nd/memscope/issues/41)

### Source integrity during memory writes

The first original HaluMem-Medium session produced six confirmed Mem0 writes.
The same MemSpec rule checked each immutable write against the content of
its actual extraction request. An independent review confirmed a valid
personal fact and a different memory that assigned the user's family detail
to the wrong people. The Journal saved both decisions. The Workbench opened
the Finding and its original extraction. No answer labels entered the check.

An exploratory combined Terra Low review missed the attribution error.
Separate Terra Medium decisions agreed with the independently confirmed
violation and classified the other five writes as supported candidates.
Keep those candidate verdicts distinct from independently verified results.
The expanded native preflight processed 13 original ingestion batches with
complete extraction responses and 169 pending write checks. It qualified
the capture and evaluation handoff for that prefix.
[Source-integrity scan](../benchmarks/README.md#plan-a-source-integrity-scan)

The bounded HaluMem-Medium development replay used history 15 and its first
four sessions with the pinned Mem0 and llama.cpp profile. It recorded six
extractions, 28 committed writes and 28 Selected predicates ready for
independent review. One observed write changed consideration of a family
vacation to active planning. The first recall slot supplied that wording
to the model, and the answer repeated it. The captured input and committed
version could be checked independently of any benchmark answer.

An ingestion-only repeat of the same prefix recorded all six valid
extractions and 28 writes. The vacation predicate had identical inputs.
A separate review of those inputs saved a `Violated` result and read it
back from the same disposable Journal. The other 27 checks remained pending.
The current verification contract takes witness positions for a supporting
verdict. It rejected a position on the violation, so the stored negative
decision contains the explanatory basis and the ordinary check references.
The check was private. Workbench publication and automatic warning are
separate acceptance steps.

Grouping the 28 resolved predicate inputs by their six actual extraction
calls would reduce the source text from 171,869 to 30,813 UTF-8 bytes before
prompt framing. This calculation holds the input content fixed. It measures
potential reuse of source text. The replay registered checks after the task.
[Acceptance plan](benchmark-evaluation.md#verify-source-fidelity-on-the-mainline)

The shared-input estimate ran offline on the same 28 pending check
records and Journal export. The bounded planner produced seven turns
with 53,460 serialized input bytes. The individual baseline produced
28 turns with 179,474 bytes. Both preserved all 28 job bindings and the
original ordered slots. A transport fixture verified per-claim response
assignment and single accounting for each shared turn. The comparison
measured input bytes and planned requests. It leaves model agreement,
early warning and total operating cost for the paired live evaluation.
[Reproduce the estimate](../benchmarks/README.md#plan-a-source-integrity-scan)

### Earlier benchmark and evaluation controls

These runs used the earlier application profile. They document the recorded observations and the evaluation workflow exercised at the time.

The pinned HaluMem development replay produced 18 observations and three native recall slots. The owner froze the official task reference and actual request before replay. Core matched the observed entry to the same terminal event, bound the frozen reference revision, and produced one pending predicate over the exact returned answer text. The check stays within the independent evaluation scope. Fixture controls reject earlier, different, missing and reused entries, and support exact retries and protected reads. The verified scope is one Selected task per prepared attempt. Cross-arm bindings, approved online dispatch and formal evaluation keep their own acceptance gates. [Benchmark reference workflow](../benchmarks/README.md#prepare-independent-reference-and-review-a-check)

A separately authorized manual Codex subscription turn reviewed that one predicate with GPT-6.1 Terra at low reasoning and standard speed. The model returned an unsupported answer candidate. An observed write contained the requested job title. The three captured recall slots and the one submitted memory fragment lacked the title, and the reply abstained. This evaluates the answer and identifies a retrieval lead. A confirmed memory cause would require the relevant pre-task state and a scoped sufficiency or intervention control. Codex reported 7,579 input tokens and 21 output tokens in about 5.3 seconds. At the standard token rate, that usage would cost about 0.192 Credits when billed entirely to Credits. The batch retains the candidate and pending check as private evidence. [Published Codex token rates](https://learn.chatgpt.com/docs/pricing#token-rates)

A fresh run of the same HaluMem development workload retained 18 observations and registered one held task predicate. An independent review of the actual returned text and frozen reference established that the response omitted the required title. The replay stored a Violated CheckResult and read back the exact result from the same PostgreSQL Journal before teardown. The approved result and review stay in private evidence. Memory attribution, automatic subscription dispatch and formal benchmark acceptance remain open. [Review a pending check](../benchmarks/README.md#prepare-independent-reference-and-review-a-check)

A HaluMem-Medium employment transition replay confirmed that a stale unemployment claim remained in a complete 95-record Mem0 inventory alongside the later employment. In an independently restored copy, a Continuous rule over the original native text recorded a Finding before the next preregistered original question was dispatched. The original evidence, exact rule, immutable snapshot and subsequent task establish the temporal order. The later task still received an unrelated first recall slot. A separate native replacement satisfied the state obligation while leaving the actual task request and answer unchanged. The original behavior did not qualify this candidate for authorized application. [Evolution workload](../benchmarks/manifests/dev-halumem-evolution.json) · [Continuous admission](memspec.md#rule-approval-and-check-admission)

The two-session HaluMem utilization workload independently required a previously stated employment fact at the sole decision request. Real Mem0 returned the fact at recall position two. The tool-free Target injected position one only. Core matched the approved task and capture boundary, resolved the injected origin, and retained a private Violated check over the actual submitted memory. The application completed with an abstention. This verifies one memory-use obligation, while answer causation and a qualified repair need a separate comparison. [Reproduce the memory-context check](../benchmarks/README.md#verify-a-memory-context-obligation)

## Locked dependencies and roles

| Area | Verified implementation or future gate |
| --- | --- |
| Rust and browser | Rust 1.99.1, Axum 0.8.9, SQLx PostgreSQL, official rmcp 3.12.1, and Node.js 26.13.1 with pnpm 12.23.0. The actual dependency graph is locked in Cargo.lock and pnpm-lock.yaml. The local browser uses strict TypeScript and same-origin JSON validation. |
| Target and storage | Python 3.14.10 container, uv 0.13.5, Mem0 2.2.1, qdrant-client 1.20.0, SQLite in the Python runtime, Qdrant 1.20.3, PostgreSQL 19.0, and llama.cpp 1.1.1, OpenAI Python 3.69.1, and OpenAI Agents SDK 0.27.0 in the verified environment. The image references, uv.lock, and model profile pin the implementation. |
| Protocol and operations | The development HTTP API and event schema stay at v1. Standard-library benchmark loaders sit outside Core. Full Rust-derived JSON Schema and its cross-language conformance tests belong to the protocol gate. |
| Internal observability | Use internal logging independently of the Journal. An optional OpenTelemetry integration can correlate valid authorized existing context after verification. It leaves Memory IR, tracing providers, sampling, and customer instrumentation ownership intact. |
| Release supply chain | Verify license, vulnerability, and maintenance evidence. Use cargo-deny, pip-audit, pnpm audit, and an SBOM for the actual release artifacts. Benchmark data rights are reviewed separately from code and model terms. |

[Model profile](../examples/benchmark-agent/model-profile.json) · [Target image definition](../deploy/containers/benchmark-agent.Dockerfile) · [Compose services](../deploy/compose.yaml) · [Development checks](../CONTRIBUTING.md)

## Acceptance commands

Run contract, loader, and implementation checks with `./scripts/check`. Run `./scripts/check browser` for real HTTP, MCP, browser navigation, and PostgreSQL rebuild. These checks run without local model calls. Run `./scripts/check mem0` for the native controls with local llama.cpp and disposable Compose storage. Use a benchmark manifest to run an original history and task. [Run a benchmark case](../examples/benchmark-agent/README.md)

The development container verifies which files are mounted for trusted Target code and uses local host networking. Runner needs a separate execution profile with independently verified filesystem, network, credential, time and budget boundaries.

## Read-side non-interference

- `./scripts/check journal` exercises three arms from the same expiring-memory fixture. At the same later task, the record expired both with no inspection and with three HTTP and three MCP reads from the real PostgreSQL Journal. Three extra native recalls refreshed expiration and kept the record visible. The fixture demonstrates how a backend with access-triggered updates can change future behavior during debugging. [Expiration control](../tests/integration/journal/cases/queries/non_interference.py)
- `./scripts/check mem0 --snapshot` compares two restored copies of real Mem0 OSS 2.2.1 with Qdrant and SQLite. Three extra scoped searches in one copy left the inspected point version, payload, vector, SQLite history, and recent messages equal to the control. Both copies returned the same record at the next search. The test uses fixed embeddings and covers those state surfaces in the pinned configuration. [Native restore and search control](../tests/integration/backends/mem0/README.md#check-native-baseline-restoration)

Release qualification requires four comparable runs covering no capture, capture alone, capture with analysis, and capture with isolated experiments. Compare native calls, arguments, result and error behavior, state effects, resource use, latency and capture loss. The SDK's additional P95 latency target is the greater of 5% of baseline and 5 ms. [Release criteria](roadmap.md#release-criteria)

## Remaining acceptance gates

| Gate | Evidence still needed |
| --- | --- |
| Benchmark Agent and SDK | Requalify the pinned STALE workload on the new application and extend native capture and multi-source coverage beyond the HaluMem and scoped controls. Keep later Harness and Store compatibility tests independent. Retain negative and inconclusive cases. [Target capture](https://github.com/CuB3y0nd/memscope/issues/3) · [Model feasibility](mem0-feasibility.md) |
| Memory IR and Journal | Exercise the nine-event observation contract, exact content and business-time provenance, distinct invocations and task termination, capture failures, authorized historical evidence, and consistent read scopes across SDK, HTTP, MCP and Web. [Architecture](architecture.md#journal-and-historical-queries) · [Preview API](journal-contract.md) |
| Independent evaluation | Verify MemSpec with Selected and Continuous admission, approved subject-bound inputs, historical read permissions, actual observation and snapshot boundaries, held-label isolation, sound incomplete-evidence results and conformance. Audit the original MemTraceBench traces separately from new runs. [MemSpec](memspec.md) · [Offline attribution](https://github.com/CuB3y0nd/memscope/issues/12) |
| Runner and Patch | The Runner preflight verified a bounded real llama.cpp request, scoped denials, timeout and teardown on rootless Docker. It is a component check. Release requires real cold baselines, independent writable copies, ordinary application startup, per-request and per-source evidence, and an actual native patch with independent control, normal regression and safety checks. [Native restore](mem0-capture.md#verify-a-paired-native-snapshot) · [Runner preflight](https://github.com/CuB3y0nd/memscope/pull/31) |
| Finding, Analyst and Workbench | The offline App Server preflight verified effective container limits, one authorized Journal read, a denied tool and cleanup on both the local rootless test host and hosted CI. Credentials, provider egress and durable recovery require separate acceptance. Selected checks already produce public Findings for the Workbench. Verify automatic early risk discovery, scoped model turns and stopping rules, then exercise Verification and the Rules lifecycle with actual authorized records. [Analyst preflight](analyst-runtime.md) · [Verified isolation preflight](https://github.com/CuB3y0nd/memscope/pull/34) · [Workbench](architecture.md#workbench) |
| Release | Verify native application and state and behavior rechecks on an independently approved quiescent demo, evidence retention and recovery, deployment and supply-chain checks, actual safety controls, and finite feedback on qualified data. Verify availability and terms separately for MemEvoBench and any external safety data. Publish formal counts, gaps and the verified release level. [Release criteria](roadmap.md#release-criteria) · [Evaluation policy](benchmark-evaluation.md) |

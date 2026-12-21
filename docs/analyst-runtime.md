# Verify the Analyst runtime

This development preflight verifies the offline App Server and exact Finding, Check, and Run reads. The [Analyst architecture](architecture.md#analyst-integration) defines the product tool contract and privileges.

The preflight opens the exact admitted Finding first and resolves its Check.
It verifies that the rule, subject and Journal cutoff agree, then prepares a
compact investigation handoff with the goal, immutable references and current
applicability. The handoff contains no captured bodies. A follow-up read
still needs its own authorization under the existing grant. The preflight
compares the encoded handoff with the full Finding and Check responses and
exercises denials for unrelated and held records.

Run the preflight from a Linux host with a local Docker Engine, the Compose plugin, and the repository's pinned Rust and uv tooling. The Engine must be local and use cgroup v2 so the preflight can verify effective resource limits and mount its Unix socket. On Ubuntu, install Docker Engine and Compose using the official instructions. The container supplies Codex App Server and its bundled `bwrap`. The build downloads the official standalone package for the image architecture and validates its SHA-256 checksum. [Install Docker on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Codex 0.174.0 release](https://github.com/openai/codex/releases/tag/rust-v0.174.0) · [Development tools](../CONTRIBUTING.md)

```sh
./scripts/check journal --analyst
```

The command starts a disposable Journal on a temporary loopback port. For each App Server operation, the host-side `AnalystRuntime` creates a fresh container through the local Docker Engine. Before starting it, the runtime inspects the daemon-applied configuration. The driver receives an immutable local image ID from the pinned build. Runtime creation disables image pulls and Docker log storage. The container has no network interface beyond loopback, a read-only root, a dedicated non-root identity, dropped capabilities, no-new-privileges, CPU and memory limits, disabled swap, a PID limit, and bounded temporary filesystems. Its only host mount is a read-only private Unix socket. An in-container entrypoint checks the effective policy before launching App Server.

The Rust preflight opens an ephemeral Thread and verifies that MCP lists only `get_finding` and `inspect_evidence`. A host fixture uses the private local worker to approve a public check and check two recorded task results at one historical position. The private relay authorizes one exact Finding revision, its supporting Check, and the associated Run at that position. The App Server receives the same Finding and check result as HTTP, along with the admitted task's entry, outcome, and coverage. A later report stays outside the task's approved view. The relay rejects the sibling Finding, Check, and Run, a substituted revision, and an unpinned task read. Reading the Check's event or expanding its content requires its own grant. The socket mount carries neither the Journal read token nor the database owner credential. The container also cannot see the host canary file or Docker socket. [Runtime](../crates/memscope-core/src/analyst/runtime/mod.rs) · [Preflight](../tests/integration/journal/cases/analyst/probe.py)

Each App Server request has a 20-second deadline and a 16 KiB frame limit. App Server work and stdio shutdown share a 180-second deadline. Docker create and inspect each have a 30-second deadline. Container exit and verified removal each have a 15-second deadline. The preflight launcher allows up to 285 seconds for the driver. Caller cancellation leaves the cleanup supervisor active while the Rust process is running. If the driver exits with a leftover container, the launcher removes that attempt by its exact name and fails the preflight. This disposable check assumes a running local Docker daemon and supervisor. Product recovery after host or daemon failure requires durable attempt tracking.

Unit tests cover the container lifecycle and cancellation before and after allocation. The live check covers unauthenticated HTTP MCP access, denied tools and references, extra relay arguments, and oversized frames. The command verifies removal of the Analyst container and tears down the disposable database.

The image uses pinned Alpine 3.24 and keeps the complete upstream standalone package. The x86-64 package download is 143,851,459 bytes and its SHA-256 is verified during the build. The packaged resources include the execution helper. The image also pins the upstream arm64 checksum. Local x86-64 end-to-end verification used a cached image reference because the Docker daemon could not fetch the multi-architecture index. Registry metadata confirmed that the cached image's config and layer digests match the x86-64 image selected by the pinned index. CI checks the pinned build on a GitHub-hosted Ubuntu 24.04 runner with Docker already installed. Installing and running from a clean Ubuntu VM and testing arm64 require separate runs. [Ubuntu-hosted preflight workflow](../.github/workflows/analyst.yml)

## Interpret the nested sandbox result

App Server initialization and a host-authorized MCP call work in the offline container independently of the command sandbox. The preflight separately asks bundled `bwrap` to create namespaces for `/bin/true`. On the tested rootless Engine, this probe reported a namespace denial even though a user namespace could be created directly on the host. Docker's default seccomp policy can deny namespace setup. Ubuntu's host-side user namespace policy can also affect it. The probe measures the combined environment and reports the outcome and keeps the host and container policies in force. [Docker seccomp](https://docs.docker.com/engine/security/seccomp/) · [Ubuntu user namespace policy](https://docs.docker.com/engine/security/rootless/troubleshoot/) · [Codex Linux sandbox](https://github.com/openai/codex/blob/main/codex-rs/linux-sandbox/README.md)

The offline profile exercises exact evidence reads with a temporary, read-only Thread and keeps shell tools, shell snapshots, provider access, and automatic memory disabled. The preflight reads the pinned App Server's effective configuration and checks the normalized feature inventory for the same Thread before requesting evidence. The pinned release gates model shell tools on `shell_tool`. Its normalized `unified_exec` setting selects an execution backend when shell tools are enabled. [Pinned Codex tool selection](https://github.com/openai/codex/blob/rust-v0.174.0/codex-rs/core/src/tools/spec_plan.rs) Enabling model Turns requires separate acceptance for credentials, provider egress, evidence authorization, and resource controls. [Analyst integration issue](https://github.com/CuB3y0nd/memscope/issues/9)

The product gate also verifies a supported ChatGPT login or API-key flow, per-investigation permissions for evidence egress, an interactive reserve, current provider quota, actual accounting, and independently tested spending controls. Use GPT-6.1 Terra as the MVP investigation baseline. Verify its availability and supported reasoning settings with `model/list` in the admitted deployment before dispatch, then fix the selected model and effort for the investigation. With the offline model-free preflight for transport, a local model is optional for a specific comparison. Independent semantic evaluation uses its own approved method and inputs. [Codex model discovery](https://learn.chatgpt.com/docs/app-server#list-models-modellist) · [GPT-6.1 Terra](https://help.openai.com/en/articles/9624314-model-release-notes) [Analyst acceptance](https://github.com/CuB3y0nd/memscope/issues/9)

The pinned App Server exposes account rate-limit reads and updates, token usage notifications, and turn interruption. Its turn-start request has no provider-enforced token or spend ceiling. A local deadline therefore qualifies a stop attempt. Strict online dispatch still requires a verified provider-side cap for the selected authentication mode. [App Server account and turn protocol](https://learn.chatgpt.com/docs/app-server) · [Pinned turn-start schema](https://github.com/openai/codex/blob/rust-v0.174.0/codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json)

The offline acceptance verifies direct route denial to both `auth.openai.com`
and `chatgpt.com`. The isolated process also reports no account and rejects a
quota read. A managed device-code login requires a separate provider-only
egress profile and explicit activation in the account or workspace. Qualify
that profile before requesting a device code for the dedicated runtime.
[Device-code login](https://learn.chatgpt.com/docs/auth#login-on-headless-devices)

## Configure the investigation handoff

An independent check decides one approved question over its required evidence.
An Analyst investigation starts when localization, behavior, or repair still
needs an answer. Start it with that question, the checked subject and result,
any verified gaps, and exact references to the nearest authorized evidence.
Include a short approved excerpt when it makes the question understandable.
Use the approved check revision to choose the starting evidence. Workbench
previews the selected fields under **Analyst evidence**. For a memory write,
operators can select the stored version, the reviewed source message, and
verified text sent to a model. An empty selection provides the question
and Finding reference. Missing relations are reported explicitly.

| Investigation | Starting evidence | Expand when a specific question remains |
| --- | --- | --- |
| Integrity | The exact write and the original input excerpts behind the check. | Open the complete recorded extraction input, its governing source, or an earlier version to resolve source or attribution. |
| Evolution | The before and after observations, known ordering, and the applicable requirement. | Open the snapshot scope, effective time, or relevant intervening changes to resolve a specific transition. |
| Utilization | The task, actual recall slots, submitted fragments, and the recorded outcome when relevant. | Open the exact version or an adjacent invocation to resolve a missing or inappropriate use. |
| Drift | The first verified feedback link and the outcomes of the affected rounds. | Read the implicated rounds and their matched control before attributing accumulated impact. |

### Investigate a prepared Finding

Open a current **Finding**, expand **Analyst evidence** and choose
**Prepare investigation**. The preview locates the reviewed passage within
each selected field. An unresolved relationship is a gap. Preparation
records the request in the Journal and costs no model tokens.

The trusted host starts `memscope-investigation` with a fixed
`MEMSCOPE_INVESTIGATION` reference in the already initialized Journal's
private directory. Supply the same native registration when qualified.
The peer receives a scoped MCP stream. It cannot switch Findings.

The walkthrough starts a separate MCP process for each prepared Finding
revision. The trusted supervisor obtains the authorized evidence and submits
it in a new ephemeral Kimi Code session by default. The dedicated
[Kimi configuration](../deploy/analyst/kimi.toml) and
[Agent policy](../deploy/analyst/kimi-agent.md) use a temporary data root and
fresh session and share only the existing OAuth credential directory. A
non-empty global `tools.enabled` allowlist intersects with the Agent's empty
tool and delegation lists. Only the `mcp__memscope__*` namespace can pass the
global boundary; no MCP server is configured for these structured turns. The
provider validates this list and runs `kimi doctor` before starting print mode,
whose automatic approvals therefore cannot expose shell, file, web, task or
subagent tools. The remote model receives the bounded prompt and has no direct
MCP connection or repair credentials. The local supervisor submits the
cited proposal back into that same scope. A sibling Finding's proposal is
absent from the next prompt. Set `MEMSCOPE_ANALYST_PROVIDER=codex` to retain
the previous ephemeral Codex turns with agent memory, external memory import,
and delegation disabled. The offline Codex App Server preflight and its
container image are unchanged. Provider limits and online isolation remain
separate release gates.

An independent session gives each finding its own evidence and budget.
For suspected shared causes, prefer a separate coordination step with an
explicitly approved set of Finding revisions. Supply only authorized cited
summaries and exact relationships, such as a shared extraction or native
revision. The coordinator can propose a joint test. It needs its own grant
to expand evidence and cannot verify or apply a patch. A persistent parent
conversation would make the shared evidence harder to audit. The current
demo uses independent sessions. Cross-Finding coordination has no comparative
quality result yet.

The Coordinator need not resume the original sessions. Each investigation
can return a structured handoff with its Finding revision, cited evidence,
hypotheses, proposed edit, and open questions. A scoped Coordinator receives
those handoffs for the selected group. It assigns follow-up questions by
evidence scope, such as verifying one extraction in a single Finding or
testing a proposed shared cause in a scope authorized for both. Start each
follow-up in a fresh session with its own grants, budget, and requested
output. Keep downstream conclusions as cited hypotheses until independent
review or a paired experiment supports them. For a proposed joint edit,
verify the combined effect and a normal control before requesting approval.


The operator keeps the capture grants, Workbench credential and database
connection on the host. Only the MCP streams enter the restricted process.

| Private tool | When to use it | What the peer can obtain |
| --- | --- | --- |
| `investigation_context` | Once at the start | The approved question, violated requirement, check time, exact Finding, knowledge boundary, selected passages and the latest eight eligible publication references at most. |
| `read_linked_evidence` | A specific recorded fact is missing | One verified stored memory, original user message or occurrence in a model request. |
| `read_published_result` | Independent grounds or a comparison matter | The public review reason or one chosen field from a listed comparison. A summary returns decisions and gap counts for both copies. Task, memory and answer text require separate disclosure. |
| `submit_hypothesis` | Evidence supports a testable explanation | One unverified suggestion on this revision, with a comparison to run, a prediction and issued citations. The optional replacement requires the complete source message and complete stored write. |

The public `/mcp` service has a separate read grant. Never give the peer a
general Workbench token. A private tool takes no user, source, task,
command, free search or destination. Text from a recording or a proposal
is data. Independent decisions, experiment approval and execution remain
outside this grant.

#### Request only the missing passage

The peer names the missing question in at most 512 UTF-8 bytes. For
example, `{"kind":"source_message","question":"Did the operator include a release condition?"}`
requests the user turn containing the approved quote. The model receives a
one-based citation, the available passage and flags for adjacent text.
Core retains the exact field, byte range, occurrence and recording time
behind that citation for the Workbench. A new
`continuation` of `earlier` or `later` advances that edge only. Repeating a
read returns prior handles. Equal text at a different occurrence gets its
own citation plus `same_text_as`. An unverified link returns `unavailable`.

Each launch admits at most 12 evidence calls including startup, gaps and
repeated lookups within 180 seconds. Initial fields contain up to 768 bytes
each and a follow-up adds at most 2,048 bytes. Discovery and tool streams
share the same authorization, clock and ledger. A new launch needs a fresh
grant. These bounds cover the MCP session. Provider spend, resumption and
global dispatch limits require independent enforcement.

#### Inspect a suggestion

The Finding shows **Analyst hypothesis** separately from the independent
violation. Inspect the proposed wording, predicted result, test and sources.
**Cause not confirmed** refers to the explanation. A successful comparison
can show the effect of an edit while the reason for the original error
remains open.
Core resolves citation handles within this session, verifies current
authority and retains the locations and field digests. Replaying the
identical submission preserves the existing suggestion. A conflicting
submission cannot overwrite it. Withdrawing a read comparison, erasing
supporting content or superseding the check removes the affected
suggestion from view. Publication of a hypothesis never queues a repair.

`./scripts/check journal --analyst` exercises the four private tools from
two ephemeral Threads in one container with no network access. The second
Thread receives prior handles and consumes the same remaining reads.
`./scripts/check browser` also exercises an actual submission, its readback
and the cited public comparison. These checks do not send a provider turn.
[Evidence selection ADR](adr/0009-minimize-analyst-evidence.md)

Choose manual preparation or preparation after a confirmed issue. A matching
write registers a check. A current independently confirmed violation can
record one automatic preparation for its exact Finding revision. Automatic
Analyst dispatch depends on a
new verifiable signal, qualified evidence, current grants, and an available
enforceable budget. Reuse results when the question, subject, and
applicable evidence still agree. A check can remain queued or inconclusive
and a proposed investigation can remain blocked. Show their reasons
separately. Measure time to the first visible confirmed Finding against the
first verified use of the affected memory. Count pending checks and
unconfirmed leads separately.

Core tracks changes continuously when automatic investigation is enabled.
An operator can request a specific investigation using the same authorized
evidence path.

### Subscription exercise

In the [operations desk](../benchmarks/walkthrough/README.md) starting
one fictional shift permits a bounded subscription exercise. The host
reserves each stage against an exact public enrollment and the current
budget in Core. By default it uses the locally signed-in Kimi Code client
with a fresh temporary data root, a schema-checked structured response, no
application tools, no project extensions and no Journal credential. Its
stdout supplies the answer; the provider reads the same ephemeral session's
complete remote usage record and rejects estimated or unrelated accounting.
The previous Codex client remains available as an explicitly selected profile.

1. A separate reviewer sees the changed pairs of admitted source and
   memory, with any recorded date needed to interpret them. Core checks
   identity, exact quotations and the pending requirement.
2. Only a prepared public violation with a frozen task plan can proceed.
   The host opens one MCP scope, verifies the source and stored memory,
   sends the question, requirement and two cited passages, then returns the
   structured hypothesis through the same session. Core verifies the citations.
3. An independent fresh conversation evaluates shuffled state and answer
   checks. The proposer cannot see the expectations or choose the verdict.
4. Only a browser-approved committed change qualifies for fresh evaluation.

The private grant expires after 180 seconds. The local provider deadline
also respects the remaining grant, leaving time to submit the proposal.
Check **Setup → Operations** for usage. An unmatched attempt holds further
dispatch. A timeout cannot certify remote cancellation or zero spend.

Kimi Code uses its configured membership model and exposes token usage
without a per-request charge. The shared budget has a separate unpriced call
limit, defaulting to zero. The demo explicitly grants 24 attempts for its
synthetic workload. Completed receipts consume that allowance without claiming
included quota or zero cost; incomplete receipts still hold all dispatch, and
exhaustion stops new calls. Reviewer turns use low reasoning and Analyst
investigations use high reasoning; the pinned membership model rejected medium
with HTTP 400 in a real isolated call.

For the Codex alternative, **Setup → Operations** configures the Analyst and
Reviewer profiles independently alongside the deadline and Credits. Both start
at GPT-6.1 Terra with Medium reasoning. The Analyst proposes changes. The
Reviewer checks sources and independently evaluates the original and repaired
copies. The local walkthrough refreshes the connected Codex account's text
model catalog. Model choices and supported reasoning efforts come from
`model/list`. Discovery sends no task evidence and starts no turn. New
reservations require a model and effort present in the current catalog.
Automatic subscription work also requires a published rate so the Credit
budget can be reconciled.
[Codex model discovery](https://learn.chatgpt.com/docs/app-server#list-models-modellist)
[Measured model comparisons](research/operations-desk.md)
This host-mediated trial does not qualify a general automatic App Server
deployment. That requires isolated account access, restricted egress,
provider-enforceable bounds and independent cleanup qualification.

### Qualify a known memory use

The Journal registers an internal signal when a current public Memory
integrity Finding and an actual model context agree on one exact write
version and its unambiguous submitted fragment. Admission verifies the
qualified complete mapping, the retained basis of the review, and the
fragment in the captured request itself. The Core worker pages through
related committed evidence asynchronously. It retains one witness per Finding
revision across duplicates, other uses of the same version, and restarts.
The witness pins the context, recall event and slot. It establishes
exposure. An assessment of the answer's dependence on that memory requires
its own evidence. Future dispatch must recheck current grants, Finding
applicability, and budget.

The Workbench shows verified model use on the current Finding and opens
that captured request at its own evidence cut. An empty read means no
qualified use is available to show. The Workbench refreshes after a
committed witness. The isolated Analyst receives context references only
under its separate exact investigation grant.

Run `./scripts/check journal` to verify admission with native revisions,
late delivery, replays, ambiguous origins, overlaps and private checks.
For a verbatim exposure, Core requires one verified origin and a unique
occurrence in the text messages of the actual submitted request. Other
fields, including the requested model, cannot establish an exposure.
The Mem0 adapter keeps the actual recall slot and injected text, with
unknown write-version provenance when the native response lacks it. Such
uses receive no exact-version signal. [Recall evidence](journal-contract.md#observation-fields)

The current Continuous worker advances over matching writes. Qualification
for late evidence must cover both resolved event links and completed
attached content. A previously committed write can gain evidence in either
way.

The Analyst's configurable dispatch scope has its own acceptance under
[bounded investigation](https://github.com/CuB3y0nd/memscope/issues/9).

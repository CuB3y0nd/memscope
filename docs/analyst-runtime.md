# Verify the Analyst runtime

This development preflight verifies the offline App Server and exact Finding, Check, and Run reads. The [Analyst architecture](architecture.md#analyst-integration) defines the product tool contract and privileges.

The [Codex deployment](../deploy/analyst/codex/) owns the App Server image
and Compose service. The [Kimi deployment](../deploy/analyst/kimi/) owns
the pinned CLI image, native configuration and role policies. Provider adapters live under
`memscope_runner.workflow.providers`. The shared workflow reserves turns
and records usage for both providers.

The preflight opens the exact admitted Finding first and resolves its Check.
It verifies that the rule, subject and Journal cutoff agree, then prepares a
compact investigation handoff with the goal, immutable references and current
applicability. The handoff contains no captured bodies. A follow-up read
still needs its own authorization under the existing grant. The preflight
compares the encoded handoff with the full Finding and Check responses and
exercises denials for unrelated and held records.

Run the preflight from a Linux host with a local Docker Engine, the Compose plugin, and the repository's pinned Rust and uv tooling. The Engine must be local and use cgroup v2 so the preflight can verify effective resource limits and mount its Unix socket. On Ubuntu, install Docker Engine and Compose using the official instructions. The container supplies Codex App Server and its bundled `bwrap`. The build downloads the official standalone package for the image architecture and validates its SHA-256 checksum. [Install Docker on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Codex 0.179.0 release](https://github.com/openai/codex/releases/tag/rust-v0.179.0) · [Development tools](../CONTRIBUTING.md)

```sh
./scripts/check journal --analyst
```

This check starts PostgreSQL and the Journal on disposable loopback
addresses. It exercises permitted reads, cross-Finding denials, an
undisclosed check, repeated requests and missing citations. It also
negotiates the private investigation tools against a real App Server
without a model call. The [pinned image](../deploy/analyst/codex/Dockerfile)
uses the upstream 0.179.0 standalone package and verifies its archive
digest at build time.

## Interpret the nested sandbox result

The outer container has a read-only root, temporary state, bounded
resources and a private network namespace. It receives no Target mount,
database credential or Docker socket. The offline run verifies that the
account and direct provider routes are unavailable. A separate namespace
probe with the bundled `bwrap` failed on the tested host. Keep shell
and command execution disabled. An offline MCP success does not qualify
arbitrary command isolation.

## Configure the investigation handoff

A registered source check controls the question, the initial evidence
and preparation on a confirmed violation. Preparation pins a Finding
revision. It can happen without a provider request. **Trigger** exposes
the settings. The **Investigate** dialog previews the handoff when manual
preparation is available.

The local exercise selects the stored memory and reviewed user message.
These are the minimum full citations required to propose an edit.
A custom selection can start with less. An optional verified model
request needs an exact memory-use relationship. Unavailable input stays
unavailable. See the [evidence selection ADR](adr/0009-minimize-analyst-evidence.md).

### Investigate a prepared Finding

The trusted worker opens one authorized MCP peer for the exact Finding.
It negotiates the schema and tools using the same private MCP service
available over stdio. The host reads `investigation_context` once through
that peer and sends the approved result with the initial model request.
Its citations are already available when the Analyst proposes an edit.
The Analyst can use its first model response to submit a proposal or
request missing evidence.
An operator can prepare an investigation from a completed reply listed
in the Finding's **Investigate** dialog. Core admits a reply only when its
task actually received the independently reviewed memory version.
The selected task's input, submitted memory fragment and answer enter
the bounded handoff and must be cited. Reads stay within this frozen
task and the original write's evidence. Task investigations can ask for
one bounded passage from the exact submitted model request when the
initial fragment leaves a question unresolved. A Trigger-prepared investigation
continues to follow its first verified use.
The Finding identity and Journal cutoff stay in the host. The model
receives the applicable question, evidence, available citations and any
continuation or coverage flags. [Memory debugging experiment](research/memory-debugging-experiment.md)
The [bridge](../crates/memscope-server/src/transport/mcp/bridge.rs)
checks Thread, Turn, tool and unique call ID before dispatch. It sends
one structured result for each call. The guest receives no Journal
connection information.

| Tool | Evidence or outcome |
| --- | --- |
| `investigation_context` (host) | Approved question, requirement, initial passages, comparison references and remaining allowance |
| `read_linked_evidence` | One field reachable through a verified relation |
| `read_published_result` | An approved review or comparison field |
| `submit_hypothesis` | A cited explanation, two proposed tasks, prediction and optional replacement |

#### Request only the missing passage

Name the missing information and follow a verified relationship. The
peer rechecks the grant and shares a read allowance across calls. It can
follow a write to one field of its actual extraction input, including the
reference date supplied to the extractor. A cited original message includes
its own verified business time when the Journal can resolve the original
task input. Journal receipt and check times do not date the message or a
newly proposed task. After a verified use, the peer can
read that hit's original recall position or the same task's final text
answer. Each field is limited to one 2 KiB passage per read. Continue
only when the nearby bytes are needed. Repeated text resolves to a
citation, and exact occurrence identities remain in the Journal.

For a repair revision after a verified affected-answer failure, the owner
can release the recall positions of unchanged companions actually submitted
on both copies. Read one such memory or its original message using the
position supplied with the feedback. These reads use the same allowance
and exact citations. A companion's presence only establishes what the
model received. Its source and an isolated test answer different questions
about the fault.

#### Inspect a suggestion

A submitted proposal belongs to one Finding revision. The initial MCP
response includes the approved public reason and exact verified quotes,
when available. The proposal's `affected_task` should isolate the disputed
fact and ask a question whose answer differs between the flagged memory and
the verified source. Its `normal_task` should exercise a separate useful fact. An edit
needs full citations for the reviewed user message and the memory.
An explanation without a replacement remains a hypothesis.

A fresh ephemeral session reviews the approved finding, source, write
and proposed questions. It establishes criteria independently of the
proposed edit and future results. The reviewer can permit one revision
within the same budget when the evidence supports a better pair. Only
the revision turn sees the feedback. A fresh reviewer must accept the
revised pair. The Journal binds the exact approved tasks and criteria
to both copies. A failed judgment or unmet condition is available under
[Finding progress](journal-contract.md#follow-investigation-progress).
A separate evaluation receives shuffled observations and frozen
requirements without identifying the arms. The same review judges overall
answer correctness and whether the specified fault occurred. Application to a stopped
target still requires a [one-time approval](runner-isolation.md#approve-a-verified-change-for-a-stopped-demo).

### Subscription exercise

The [launcher](../benchmarks/walkthrough/README.md) publishes the dedicated
Kimi catalog and, when configured, discovers the signed-in Codex catalog
using App Server. The local owner enrolls a specific continuous check.
**Settings → Models and Budget** stores independent Analyst and Reviewer
profiles. Kimi K3.1 Pro uses the exact alias `kimi-code/k3.1-pro` and
supports Low, High and Max reasoning. Core rejects provider, model or effort
substitution. The fresh demo selects Kimi K2.8 Preview; an operator's saved
K3.1 Pro or Codex selection takes precedence.

Each Codex turn starts a new read-only App Server with temporary account
state and no shared agent memory. The host delivers the login over private
stdin after container inspection. Direct networking stays off. A private
relay permits only a TLS tunnel to `chatgpt.com:443`. The Reviewer has no
tools. The Analyst sees three negotiated declarations for follow-up
reads and proposal submission. The
[Thread policy](../crates/memscope-core/src/analyst/thread.rs) rejects
unexpected tools, hidden environment access and incompatible settings.

Kimi starts a new, inspected guest under the same Docker profile as Codex.
Both use an immutable local image ID, a non-root user, a read-only root,
a private network namespace and bounded temporary storage and resources.
The worker supplies a copy of the Kimi OAuth access credential over
private stdin. The refresh credential and other host account files stay
outside the guest. Renew the host login with `kimi login` when needed.
The relay only permits a TLS tunnel to `api.kimi.com:443`.

The [Kimi configuration](../deploy/analyst/kimi/config.toml) restricts tools
to MemScope's four investigation operations and disables telemetry, cloud
instructions, built-in product skills and watch mode. The native managed
policy excludes user hooks and plugins. The CLI starts in an empty working
directory with an empty skills directory and no previous sessions.
A [Reviewer](../deploy/analyst/kimi/reviewer.md) receives zero tools.
An [Analyst](../deploy/analyst/kimi/investigator.md) receives one Unix socket
attached to the host's exact, single-use Finding grant. The host keeps the
database connection and read token. The guest's MCP client can only reach
the four tools through that socket.
The guest outputs bounded event and usage streams, and the worker verifies
that each container has been removed.

The pinned Linux amd64 CLI was exercised in the inspected guest using a
local TLS fixture. The review request advertised no tools. The investigation
advertised only the four allowed tools and read its granted Finding from a
disposable Journal. Both guests were removed after completion. The CLI may
request its own account configuration from the permitted Kimi host.
The offline check used synthetic credentials and no subscription allowance.

The worker reserves an attempt before dispatch. A Kimi review or investigation
consumes that reservation once, and the host verifies the
persisted proposal after the session. Kimi usage sums only complete remote
records from the fresh session without estimating a membership charge. Codex
reconciles cumulative usage from its exact Turn. An unresolved receipt stops
new requests. Complete unpriced receipts consume the explicit call allowance.
The local deadline cannot limit the final charge for a running request. A
budget edit cannot grant access to evidence. Production automation still
needs enforceable caps, identity and quota controls and independent checks of
cancellation and cleanup. See the [Kimi MCP configuration](https://www.kimi.com/code/docs/en/kimi-code-cli/customization/mcp.html),
[App Server protocol](https://learn.chatgpt.com/docs/app-server),
[pinned Turn parameters](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json)
and [local measurements](research/operations-desk.md).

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

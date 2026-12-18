# Agent memory debugging products

Ferryte is the closest published comparator in this review. Hindsight
offers native inspection, curation, and bank cloning. Letta ships committed
memory history, and Laminar ships trace-triggered detection and cached
replay. We reviewed first-party documentation, published
packages, and selected source as of 2026-12-17. Product benchmarks below are
publisher results. This review did not reproduce their runs.

## Memory debuggers

- **Ferryte.** PyPI ships the source-available Python SDK and CLI under BSL
  1.1. The latest published version reviewed was 0.3.0, classified as alpha.
  Core patches supported clients and records lineage to local SQLite. Its
  Mem0 adapter changes the metadata passed to native add calls, then records
  observations before returning. `record_answer` takes application-supplied
  artifact IDs. It supports tracing an answer back to the app's declared input
  set. Exact submitted fragments and request positions require separate
  capture. `why` ranks suspects using lineage, retrieval and textual evidence.
  The wheel and public source implement `why --replay` by probing the live
  backend at top-k plus four and filtering that ranked list locally. The
  implementation labels top-k membership `causal`. The result establishes
  visibility in the current probe under that cutoff. Historical context,
  ranking after a native change, and downstream behavior each need their own
  evidence. [PyPI release](https://pypi.org/project/ferryte/0.3.0/) ·
  [Product and adapter coverage](https://ferryte.dev/product) ·
  [Mem0 adapter](https://github.com/getferryte/ferryte/blob/7c5ffc134fd2a7115b9a87904eee334b29320cd2/src/ferryte/adapters/mem0.py#L73) ·
  [Answer hook](https://github.com/getferryte/ferryte/blob/7c5ffc134fd2a7115b9a87904eee334b29320cd2/src/ferryte/__init__.py#L50) ·
  [Replay implementation](https://github.com/getferryte/ferryte/blob/7c5ffc134fd2a7115b9a87904eee334b29320cd2/src/ferryte/oracle/replay.py#L99)
- **Ferryte verification and repair.** The CLI runs seeded CI scenarios and
  reports coverage gaps. Ferryte reports an AWS Bedrock AgentCore
  source-revocation case that changed from fail to pass after native cleanup
  of derived records. The stale-fact case stayed below pass. The public
  harness empties the test tenant's derived-record namespace after deleting
  the source event. It calls individual native delete operations, while the
  benchmark page describes a batch operation. The harness checks a bounded
  list and treats list errors as empty during cleanup. The reported result
  covers the seeded revocation probe. Selective repair and preservation of
  unrelated memories remain unestablished by this run.
  [Published benchmark](https://ferryte.dev/benchmark) ·
  [AgentCore harness](https://github.com/getferryte/ferryte/blob/7c5ffc134fd2a7115b9a87904eee334b29320cd2/benchmark/agentcore.py#L298) ·
  [AgentCore event deletion semantics](https://docs.aws.amazon.com/pdfs/bedrock-agentcore/latest/devguide/bedrock-agentcore-dg.pdf#page=427)
- **memdebug.** The published 1.0.1 release watches accessible stores, records
  snapshots in a tamper-evident local ledger, and flags suspicious wording or
  changes outside Git history. Its released demo exercises rollback on a
  synthetic Markdown case. File rollback previews changes, backs up affected
  files, checks for intervening changes, and records the result. The threat
  model limits attribution to hints from Claude Code logs. Store polling
  leaves gaps between snapshots. The rollback evidence covers file state.
  [Package and demo](https://pypi.org/project/memdebug/1.0.1/) ·
  [Threat model](https://github.com/juraj-jumic/memdebug/blob/v1.0.1/docs/threat-model.md)
- **MemLens.** An indexed project README describes write and read tracing,
  belief snapshots, and response-to-retrieval links. The repository and raw
  README returned HTTP 404 during this review. Shipped availability and
  advertised behavior remain unverified. [Project link](https://github.com/grimdalltech/MemLens)

## Backend and trace tooling

- **Hindsight.** Recall traces expose retrieval phases and ranking details.
  Recall can return source chunks and contributing fact IDs. The native API
  edits, invalidates, or restores facts and can rebuild derived observations
  when source memories are removed. Reprocessing a source document resets
  the curation of its extracted facts. The published clone API creates an
  independently evolving bank and regenerates embeddings and entity
  resolution. Copying bank configuration can carry active webhooks, so
  isolation and state equivalence need separate verification. Opt-in Memory
  Defense screens new writes and can emit notifications. LLM request
  tracing exposes usage and payloads with configurable capture and retention.
  Cloud billing includes re-embedding charges for edits and reverts.
  [Recall evidence](https://hindsight.ai/oss/developer/api/recall) ·
  [Memory curation](https://hindsight.ai/oss/developer/api/memories) ·
  [Observation invalidation](https://hindsight.ai/oss/developer/observations) ·
  [Bank cloning](https://hindsight.ai/oss/developer/api/memory-banks) ·
  [Memory Defense](https://hindsight.ai/oss/developer/memory-defense) ·
  [Trace configuration](https://hindsight.ai/oss/developer/configuration#llm-request-tracing) ·
  [Cloud billing](https://docs.hindsight.ai/cloud/billing/)
- **Zep and Graphiti.** Graphiti records source episodes and supports temporal
  fact queries. Zep v4 exposes episode provenance for derived graph data,
  separates inferred business validity from graph timestamps, and can return
  a packed context block. Debug mode records selected ingestion stages
  during an enabled window. Zep provides source-based access policies and
  native graph edits. Deleting a source episode can leave shared summaries
  and prior invalidations intact. The packed context block establishes what
  Zep returned. The consuming application supplies evidence of what reached
  the model. [Graphiti episodes](https://help.getzep.com/graphiti/core-concepts/adding-episodes) ·
  [Source traceability](https://help.getzep.com/v4/source-traceability) ·
  [Fact times](https://help.getzep.com/v4/facts) ·
  [Context search](https://help.getzep.com/v4/searching-the-graph) ·
  [Debug mode](https://help.getzep.com/debug-mode) ·
  [Access policies](https://help.getzep.com/v4/attribute-based-access-control) ·
  [Graph edits](https://help.getzep.com/v4/adding-fact-triplets) ·
  [Deletion semantics](https://help.getzep.com/deleting-data-from-the-graph)
- **Letta.** MemFS commits changes to agent memory in Git. Letta's Memory view
  shows commit history and diffs and supports editing. Root memory files
  enter each turn's system prompt. Deeper files are read on demand. The
  Agent Development Environment exposes the context window and tool
  execution. `/doctor` audits memory organization and prompt token usage.
  Optional background dreaming can revise memory, with an additional model
  review available. Commits identify stored file versions. Per-invocation
  evidence is needed to establish which file version supplied each submitted
  fragment. [MemFS](https://docs.letta.com/concepts/memfs) ·
  [Memory management and dreaming](https://docs.letta.com/configuration/memory) ·
  [Agent Development Environment](https://docs.letta.com/v1-sdk/ade)
- **Mem0.** Platform history returns per-memory add, update and delete events
  with old and new text and conversation input. Platform Dream also exposes
  the source memories for a synthesized memory. The OSS SDK has its own
  history and update/delete interfaces. These are useful native evidence
  sources. Historical retrieval, prompt assembly, and causal repair need
  separate application evidence. [Platform history](https://docs.mem0.ai/api-reference/memory/history-memory) ·
  [Dream sources](https://docs.mem0.ai/api-reference/dream/get-dream-memory-sources) ·
  [OSS SDK methods](https://github.com/mem0ai/mem0/blob/main/LLM.md)
- **Laminar.** The debugger reruns application code and can reuse supported
  model responses up to a chosen boundary or the first cache miss. The cache
  key excludes system messages. Tool effects can execute live, and native
  memory state needs its own baseline. Signals analyze matching traces and
  generate structured events for alerting. Their results are model judgments
  over captured trace content. Cloud Signals charge by analysis tokens.
  [Debugger cache](https://laminar.sh/docs/debugger/caching) ·
  [Live browser replay example](https://laminar.sh/article/browser-use-observability) ·
  [Signals](https://laminar.sh/docs/signals/introduction) ·
  [Pricing](https://laminar.sh/pricing)

## What research has measured

### Exact starting evidence can improve localization and reduce input

MemTrace evaluates diagnosis on operation graphs of previously failed memory
executions. Its source-evidence ablation on a MemTraceBench subset gives the
same GPT-5.4 investigator annotated source evidence. The subset excludes
long-context memory systems. Exact operation identification rises from
44.17% to 54.17%, while mean reported token use
falls from 1,659.04 to 1,036.69. The annotated source is privileged
information in that experiment. A live system can test the same idea with
authorized direct references it actually captured, while keeping annotated
sources and accepted causes on the independent assessment side. The paper
measures diagnosis after a failure. It does not measure pre-use coverage or
the full cost of operating a debugger. [MemTrace, Table 3](https://arxiv.org/html/2605.28732#S5.SS3)

### Diagnosing the right stage can help and can still cause regressions

MemDoctor follows evidence backward through the memory stages after
answering and retries with a repair at the identified stage. On Mem-Gallery
with a 4B backbone, accuracy rose from 72.71% to 75.63%. Its intervention
recovered 94 of 467 initially wrong answers and broke 44 of 1,244 initially
correct answers. This is question-level benchmark evidence. A persistent
native repair and a repair applied before real use require separate evidence.
MemScope can adopt the short investigation path and test normal tasks in
both arms before allowing a repair. [MemDoctor, Table 2 and §5.2](https://arxiv.org/html/2611.21019#S5.SS2)

### A dependency is a reason to recheck a record

*When Does a Memory Descendant Need Repair?* separates historically derived
records, records whose correct answers change under an intervention, and
records whose stored values are now stale. About a quarter of the structural
descendants needed repair in its controlled testbed. The paper's multi-hop
setting shows stronger dependence when all supporting links are required.
Keep lineage to identify affected candidates. Re-evaluate exact versions
against their own remaining support before extending an edit to another
record. [Structural lineage and stale state, §3](https://arxiv.org/html/2611.35443#S3)

## Implications for MemScope

### Add a focused starting point to the existing evidence view

For a memory write, open the committed version and its qualified extraction
inputs. For an existing task, show three separate points in the path, what
the backend returned, what the application actually sent to the model, and
what the model returned. Show the first verified mismatch against the
applicable standard when known. Link to the next supporting record and
show coverage gaps at the step they affect. This reuses the existing
Journal, Core, Workbench, and MCP. A shared evidence graph can grow from
the recorded relationships as callers need them. [Current memory capture](../mem0-capture.md) · [Observed context and source fidelity](../development.md#source-integrity-during-memory-writes)

Keep four claims independently legible in the interface.

| Claim | Required evidence |
| --- | --- |
| We observed this operation | Captured source, immutable subject, and qualified relation or boundary |
| This observation violates the defined requirement | An independently applicable requirement and sufficient evidence at the relevant cutoff |
| This memory affected the task under the tested conditions | An actual comparison in which the named memory intervention changes the measured behavior |
| This repair can be applied | A reproduced failure, a checked native edit, matching independent controls, and separate authorization |

If coverage for a claim is missing, explain what was unobserved and keep
the outcome inconclusive. Distinguish confirmed before first recorded use
from confirmed before first use when earlier capture is incomplete. A known
stored defect and a later task failure can also have different causes.
[Evaluation policy](../benchmark-evaluation.md) · [Isolation and repair ADR](../adr/0003-isolate-experiments-and-authorize-native-repair.md)

### Start checks on narrow evidence and reuse settled results

An agreed event and scope qualify a candidate for a check. The selected
check defines the subject, the required evidence, and the evaluation method.
Use deterministic checks for captured relationships such as an item present
in a fully observed recall and absent from a fully mapped model request.
A separate task obligation is needed to call that omission a defect. Use
one bounded semantic review when an exact source passage and committed
claim need interpretation. Coalesce repeated work that uses the same
immutable subject, claim, applicable evidence and approval. A new version,
revised authority, or changed evidence can reopen it. Keep the Analyst
available for a concrete question that the check leaves unresolved. Start
with the decisive references and allow bounded follow-up reads. This makes
model screening and broader context optional decisions with measurable cost.
[MemTrace source-evidence ablation](https://arxiv.org/html/2605.28732#S5.SS3) · [Current shared-input estimate](../development.md#source-integrity-during-memory-writes)

Reuse the same evidence view for the four research families. Integrity
starts with what a committed claim adds to its actual source. Evolution
adds a verified state at a specific time and a defined fact that should
hold then. Utilization adds the returned and submitted positions and a
defined use requirement. Cumulative drift needs qualified repeated
output-to-write-to-use links and comparable later behavior. One change or
one answer cannot establish drift. These are separate questions that can
share evidence and can report inconclusive results independently. Coverage
for one question leaves the others open. [Benchmark evaluation](../benchmark-evaluation.md)

### Verify a repair on the ordinary application

Restore two independent copies from the same verified native baseline.
Freeze the original task and an unaffected task, their independent checks,
and the matching run conditions. Make one exact native edit on the treatment
copy and verify the native after-state. Run the ordinary application and
review both captured model inputs and both answers. Show the native text diff,
what changed in the affected task and what held in the normal task. This
provides behavioral evidence beyond inspecting search results. Keep
application to the registered demo and the fresh recheck under the existing
separate approval and precondition checks. [Runner isolation](../runner-isolation.md) · [Isolation and repair ADR](../adr/0003-isolate-experiments-and-authorize-native-repair.md)

### Measure early confirmation separately from investigative savings

The retained MemScope prototype confirmed one known fault 43.56 seconds
before its scheduled question. None of nine follow-ups across three
separate histories had an earlier confirmation of a matching error. These
are counts of follow-ups and histories. They do not give fault recall or
production lead time. In a matched investigation after a suspect was
already identified, all evidence modes matched 13 of 16 independent
decisions. Giving the investigator existing verified excerpts reduced
estimated investigation cost by 28.8%. Obtaining those excerpts solely
for the investigation would have cost more than starting with the open
catalog. That result favors reusing evidence earned in ordinary operation
or prior reviews. It leaves the cost of discovering a new suspect open.
[Prototype verification report](https://github.com/CuB3y0nd/memscope/blob/95f7d2ea94c55240ca274479f53fe995344ed86c/docs/experiments/verification.md)

The first acceptance case can be a known, naturally occurring Mem0 write
that distorts its source, with a faithful write as a negative control and
an unresolved provenance control. Complete the ordinary application
comparison first. Test generalization on independent frozen histories.
Record the write time, confirmed visible Finding time, and first proven
relevant model submission. Count late results, missed faults, false alarms,
and incomplete coverage. The reference task can be scheduled in an experiment
while the report explicitly distinguishes a timed control from natural lead
time. [Source fidelity acceptance](../benchmark-evaluation.md#verify-source-fidelity-on-the-mainline)

For cost, compare ordinary trace search and reference-guided investigation
using the same permitted evidence, model, task and independent review.
First disable result reuse in both arms to measure navigation and evidence
selection. Then evaluate valid reuse over the same chronological workload.
Compare quality at equal budget and total cost at comparable quality. Include
input, output, rechecks, failed investigations, review, and experiment
cost. MemScope's earlier offline estimate reduced 28 planned turns to seven
and serialized inputs from 179,474 to 53,460 bytes. Those counts qualify
input assembly savings only. A live comparison remains necessary for
measured cost and decision quality. Keep the frozen MemSpec path as an
additional comparator with unchanged timing, evidence and evaluation.
[Earlier estimate](../development.md#source-integrity-during-memory-writes) · [Benchmark metrics](../benchmark-evaluation.md)

The resulting MVP decision is one demonstrable product action. Open a
confirmed memory write, see its source and the actual use, verify one
native change against an unaffected task, and authorize the exact change
on a demo. Automatic semantic review across the full Journal, cascade
repair, a new trace service, and formal language expansion can wait for
measured benefit. This note is a source and repository review. No third-party
product, benchmark, or model was run for it.

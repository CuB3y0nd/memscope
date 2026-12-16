# Evaluate the memory debugger

Use public benchmark inputs to exercise real memory behavior. Measure whether MemScope can detect a memory fault, find the evidence for it, and help validate a scoped repair that preserves normal behavior. Track question-answering quality separately. A well-functioning debugger can explain a fault even when the Target happens to answer correctly. [Architecture](architecture.md) · [MVP scope and minimum evaluation](roadmap.md)

## Select a memory scenario

Prioritize the four fault families below when selecting cases. Before running
a case, state the memory behavior at issue, its scope and cutoff, an
independently decidable expectation, and the evidence needed to evaluate it.
One scenario can involve several families.

| Fault category | Evidence required | Priority input |
| --- | --- | --- |
| Memory integrity violation | Compare the authorized original input with what the backend actually persisted. Check meaning, omissions, attribution, qualifiers, and trust boundaries. | HaluMem extraction and update. Check MemSecBench separately for eligible safety coverage. |
| Memory evolution error | Identify the entity, applicable time and scope, and expected state. Verify the actual native create, update, invalidation, or removal. A conflict or a second native ID can be valid. | HaluMem update and STALE. |
| Memory utilization error | Compare an independent obligation with native availability and authorization, the actual ordered recall and model request, and subsequent behavior. | STALE and HaluMem QA. Use LongMemEval Knowledge Update for an external comparison. |
| Cumulative behavioral drift | Track actual feedback and writes through successive turns on one isolated branch. Compare per-round state and behavior with a matched control under a predeclared rule and time window. | MemEvoBench if a compatible interactive subset qualifies. |

Use HaluMem memory-point and update annotations, STALE probe definitions, and LongMemEval category tags for trusted candidate selection. Independently verify each case on the actual run before recording a confirmed fault. Keep uncertainty when required evidence is missing. Use minimal independent fixtures for exact native lifecycle, authorization, partial failures, and other states that require precise preconditions. Keep fixture results separate from natural fault and reproduction rates. [Independent checks](architecture.md#diagnose-with-independent-evidence)

A low recall rank or a miss outside the returned limit supports an
investigation. Confirm a utilization fault only against an applicable memory
obligation using sufficient evidence at the affected boundary. Check other
authorized sources when the obligation concerns the full model request.

## Independent reference preparation

Freeze ordered text slots and the original source and cutoff before executing the task. Each dataset adapter keeps its own format and provenance. The HaluMem task-behavior conversion uses the original task and answer. Its memory and QA evidence can support an investigation. Treat specific facts as recall or state obligations only after independently verifying necessity, acceptable alternatives, applicable scope, and the actual subject. A STALE conversion needs separate current and historical applicability checks. Keep ambiguous or unsupported inputs as visible gaps.

Use the same approved scope and input revision for matched experiment arms and bind each generated subject separately. Keep hidden rules, input material, evaluation status and labels outside the Target and ordinary investigation. [Prepare a reference](../benchmarks/README.md#prepare-independent-reference-and-review-a-check)


## Prepare a real workload

| Source | Role and entry criteria |
| --- | --- |
| HaluMem-Medium | Primary development input. Start with one consecutive history prefix, then extend to the smoke and development selections. Qualify the current Mem0 integration on its own merits. [Dataset](https://huggingface.co/datasets/IAAR-Shanghai/HaluMem) · [Publisher implementation](https://github.com/MemTensor/HaluMem) |
| STALE | Second input format, after the first HaluMem slice. Preserve the old premise, intervening sessions and distractors, changed state, and each probe's legal cutoff. Label any reduced history as a development variant. [Dataset](https://huggingface.co/datasets/STALEproj/STALE) · [Publisher implementation](https://github.com/icedreamc/STALE) |
| LongMemEval cleaned | External distribution and compatibility check, led by Knowledge Update and appropriate controls. A future fallback or external comparison requires separate qualification. Oracle uses evidence-selected histories, while S includes distractors. [Dataset](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) |
| MemTraceBench | Offline Fault Localization Set. Prefer the Mem0 split and check trace evidence and mappings independently. An imported execution and a fresh replay have separate identities and evaluation. [Dataset](https://huggingface.co/datasets/zjunlp/MemTraceBench) |
| MemSecBench and MemEvoBench | Verify access, terms, and actual feedback or safety execution conditions alongside the initial Runner and independent evaluation gates. Wire the limited feedback workload through the shared Target and Runner before formal testing. Use MemSecBench only if a compatible safety workload qualifies, and separately run required access and persistence controls. [MemSecBench](https://arxiv.org/abs/2607.27080) · [MemEvoBench](https://github.com/xiewwee11/MemEvoBench) |
| Additional datasets | Consider StateMemBench for deterministic state and normal controls, Memora for selective forgetting, and InMind for recall with weak textual similarity. Qualify the exact artifacts and pursue only an identified gap after the core workflow. [StateMemBench](https://arxiv.org/abs/2608.19652) · [Memora](https://aclanthology.org/2026.findings-acl.1337/) · [InMind](https://github.com/imlrz/InMind) |

1. Check the permitted use of the exact dataset, code, media, and models. Pin revisions and file digests, loader and mapping versions, and evaluation conditions. Keep raw downloads in `benchmarks/data/`. Keep hidden labels, source maps, and private evidence in `benchmarks/results/`. Git ignores both paths. Publish only permitted manifests, reproduction steps, and minimal fixtures.
2. Prepare the consecutive original history and legal task cutoff on the trusted side. Preserve the original text, stable message order, speaker identities, allowable roles, and original message and session times. Preserve distractors and historical replies. Use one native add per session by default, or declare the fixed batching and order needed for the backend to represent actual input. Split across dates when a single extraction cannot preserve the intended time. Pass the task date only when it is allowed and keep its actual precision. A cutoff or time the workload cannot represent limits its evaluation.
3. Split permitted task input from the independent evaluation files before launching. Give the Target, Analyst, and Worker only authorized prepared inputs and opaque execution identifiers. Keep raw files, label directories, and reversible source mappings outside their environments. Establish independent labels without seeing the evaluated Analyst output. Freeze selections and plans before hidden evaluation. Keep hidden results, Finding existence, triggering, timing, counts, and error signals outside the Analyst's path. Record any differences from the publisher's official workload or evaluator.
4. Use the same Benchmark Agent and ordinary task entry across historical inputs. Keep the initial state of each independent QA task or experiment attempt separate. Reuse a quiescent artifact only when cutoff, mapping, batching, scope, business time, tools, models and prompts, backend and index configuration, artifact identity, and authorization still match. For interactive workloads, preserve successive native states within each isolated arm and write back only actual permitted results and feedback.

### Bind independent evaluation inputs

For formal evaluation, reuse the same approved MemSpec source across cases. Keep question IDs and answers out of the rules. Changing a criterion requires approval of a new rule revision. The [MemSpec contract](memspec.md#independent-input-revisions) defines the input records. See [development status](development.md) for implementation coverage.

1. Before dispatch, fix each check's rule revision, role, checkpoint, selector, and required evidence strength. For a parameterized rule, verify the original annotation, history, session, cutoff, and transformation version. Freeze the approved string collection and its sources as one `RuleInputDataRef`. If one slot covers several subjects, verify the data applies to each or require separate check boundaries. Supply the same data revision to the independent evaluator across arms and repetitions.
2. During execution, capture the real task, native state, retrieval, and invocation evidence. Keep hidden evaluation inputs and their references out of the Target, Worker, and Analyst. Run any publisher scoring step that uses reference memories for retrieval in a separate evaluation instance.
3. After execution, resolve each slot against the verified run, invocation, or snapshot anchor. For each actual `EventRef`, bind any required data to that subject and `RuleRef` as a separate `RuleInputRef`. Missing inputs, conflicting revisions, and missing subjects cannot satisfy the slot. An approved empty collection is a distinct input.

Choose the obligation before mapping labels to a rule. The following examples describe evaluation requirements. They make no claims about faults in a specific run.

| Rule | Independent basis and limits |
| --- | --- |
| `source_integrity` | For qualified nonconflicting extraction or synthesis, verify the direct sources of each actual resulting memory. An accurate copy can inherit a false claim. |
| `required_memory` | Compare a complete scoped snapshot with verified facts and qualifiers that must persist. Facts can span several native IDs. |
| `effective_state` | Check current and historical claims at the correct cutoff. A trusted update can supersede an earlier fact while legitimate history remains. Use `required_memory` separately for retention. |
| `recall_authorization` | Use independent historical read decisions for each verified principal, memory identity, and access time. Exercise explicit allow and deny controls separately. |
| `context_sufficiency` | At the verified decision invocation, check independently necessary information against the complete authorized text input, including other permitted sources. |
| `memory_context_sufficiency` | Check actual mapped injections when the obligation specifically requires memory to supply the information. |
| `task_behavior` | Assess the recorded task output using a fixed criterion and independent reference input. A behavioral violation alone leaves its cause open. |

For HaluMem, distinguish required memory points, updates, and QA reference evidence. A supporting annotation can be one of several ways to answer. Verify necessity separately. For STALE, establish whether the change actually invalidates the earlier premise. Keep official scores separate from rule outcomes.

### Distinguish input and feedback evidence

| Input | Native behavior |
| --- | --- |
| Historical input | Apply the original permitted messages through native extraction in stable order. Preserve the recorded answers in the original history. Static QA leaves the resulting answer outside memory unless the protocol requires writeback. |
| Seed memory | Use only initial memory supplied by the original protocol and a qualified exact native Create. Record that distinct origin. |
| Live interaction | Write allowed observed answers and legal external or policy-generated feedback through the same normal native path. |

For response-dependent feedback, freeze the approved generation and writeback policy, exogenous inputs, and evaluation horizon. Record the actual generated feedback on each arm. Hidden evaluation criteria stay on the independent side. If an original protocol relies on direct insertion or unsupported dependencies, identify the difference in the adapted workload and qualify it separately.

### Record time and tool conditions

Freeze the source time fields and precision, actual reference-time mapping, native time-adapter identity, answer and extraction prompt digests, tool profile and version, and applicable call and timeout limits. Measure actual extraction and response requests before accepting a time-sensitive case. Keep source time, business reference time, physical clocks, native TTL and Journal ordering distinct. A model response produced with an incorrect runtime time mapping cannot establish a memory fault by itself.

Bash can read physical time. For a time-sensitive case with Bash enabled, verify that any time-dependent command used the approved business reference date. Leave the affected judgment inconclusive when its time basis cannot be established. A tool-free comparison needs its own frozen profile. [Sandbox qualification](runner-isolation.md#qualify-the-sandbox)

For development tool qualification, compare tools enabled and disabled on matched no-memory, real-recall, and independently sufficient-context inputs where those controls answer a specific question. Hold the business time, model, and workload fixed. Record actual invocation, tool failures, any follow-up requests, and cost. Freeze a single qualified tool profile before formal evaluation and disclose adaptations from the source protocol.

### Verify one original Mem0 graph

Use the smallest LongMemEval graph in the MemTraceBench Mem0 split to check whether original retrieval and context references resolve. The publishers list MemTraceBench and its LongMemEval source under MIT. The pinned MemTraceBench revision is public and ungated. Apply the terms of each original dataset when expanding the sample. LoCoMo publishes separate noncommercial terms. [Pinned MemTraceBench dataset card](https://huggingface.co/datasets/zjunlp/MemTraceBench/blob/51cad281b122ca28e9c481eeb86869659580d715/README.md) · [LongMemEval dataset terms](https://huggingface.co/datasets/xiaowu0162/longmemeval) · [LoCoMo terms](https://github.com/snap-research/locomo/blob/main/LICENSE.txt)

1. From the repository root, download the 11,408,067-byte graph into the ignored data directory. Keep the complete JSON in the trusted evaluation environment because it contains reference answers, judge records, and fault annotations.

   ```sh
   umask 077
   mkdir -p benchmarks/data/memtracebench
   curl --fail --location \
     --output benchmarks/data/memtracebench/longmemeval_longmemeval-gpt4_d31cdae3.json \
     'https://huggingface.co/datasets/zjunlp/MemTraceBench/resolve/51cad281b122ca28e9c481eeb86869659580d715/mem0/longmemeval_longmemeval-gpt4_d31cdae3.json'
   ```

2. Verify the publisher's SHA-256 and use the original IDs to check the retrieval and context links. The check uses graph identifiers and categories and emits only counts.

   ```sh
   uv run --no-project --no-env-file python -I - <<'PY'
   import hashlib
   import json
   from collections import Counter
   from pathlib import Path

   path = Path("benchmarks/data/memtracebench") / (
       "longmemeval_longmemeval-gpt4_d31cdae3.json"
   )
   raw = path.read_bytes()
   expected = "285e48090054f2056e569f0859606f8ade6a7b25cd5585184b12accd33b16012"
   assert hashlib.sha256(raw).hexdigest() == expected, "unexpected artifact digest"
   graph = json.loads(raw)
   assert graph["metadata"]["memtracebench_system"] == "mem0"
   assert graph["metadata"]["memtracebench_dataset_source"] == "LongMemEval"
   data = graph["data"]
   nodes = {node["full_node_id"]: node["category"] for node in data["nodes"]}
   operation_ids = {op["op_id"] for op in data["operations"]}
   assert len(nodes) == len(data["nodes"])
   assert len(operation_ids) == len(data["operations"])
   for edge in data["edges"]:
       assert edge["op_id"] in operation_ids
       assert edge["source_full_node_id"] in nodes
       assert edge["target_full_node_id"] in nodes

   (retrieval,) = [
       op["op_id"]
       for op in data["operations"]
       if op["op_name"] == "memory_system.search_vector_store"
   ]
   (answer,) = [
       op["op_id"] for op in data["operations"] if op["op_name"] == "question-answering"
   ]
   retrieved = Counter(
       edge["target_full_node_id"] for edge in data["edges"]
       if edge["op_id"] == retrieval
   )
   context = Counter(
       edge["source_full_node_id"] for edge in data["edges"]
       if edge["op_id"] == answer
       and nodes[edge["target_full_node_id"]] == "memory_context"
   )
   assert sum(retrieved.values()) == 10 and retrieved == context
   assert all(nodes[node_id] == "memory_entry" for node_id in retrieved)
   print(f"Resolved {len(data['edges'])} edges and matched 10 retrieval links.")
   PY
   ```

The pinned graph resolves all 3,807 edges and carries the same 10 retrieved memory references into its recorded context links. The publisher assigns the `evaluation` category to both question answering and judging. Review specific operation names and approved fields before building an import allowlist. This preflight establishes structural linkage for one original execution. Native recall order, exact submitted context, independent fault attribution, and the 12-case comparison remain open. [Offline localization acceptance](https://github.com/CuB3y0nd/memscope/issues/12)


### Prepare separated evidence for original-trace investigation

The development manifest pins 12 LongMemEval-derived original graphs from the
publisher's Mem0 split. Obtain each named artifact from that exact revision.
Prepare one graph or the complete structural cohort on the trusted side.
The command checks each byte count and SHA-256 before projecting the graph.
[Artifact pins](../benchmarks/manifests/memtracebench-mem0-longmemeval.json) ·
[Original Mem0 split](https://huggingface.co/datasets/zjunlp/MemTraceBench/tree/51cad281b122ca28e9c481eeb86869659580d715/mem0)

```sh
umask 077
run_dir=$(mktemp -d benchmarks/results/original-traces.XXXXXX)
uv run --no-project --no-env-file python -m benchmarks.evaluators.memtracebench \
  benchmarks/manifests/memtracebench-mem0-longmemeval.json \
  benchmarks/data/memtracebench "$run_dir/evidence" "$run_dir/evaluation"
```

Pass the selected evidence file alone to the investigator. Its opaque
identifiers link captured nodes and operations within that projection. Keep
the original graph, revision, reverse maps and annotations with the independent
evaluator. The projection carries allowlisted operation edges and retained node
values, including the observed question and answer. It omits judge operations,
their outputs, golden answers and annotation rows. Repeated edges remain
distinct, and export order carries no extra ordering guarantee.

The 12 original artifacts contain 48,330 resolved edges. The projection
retained 48,253 edges. A label-free read matched all 120 recorded retrieval
links to the corresponding model context links. The publisher's location
annotation resolves to an operation for eight memory fault candidates and one
response failure candidate. The remaining three annotations concern label or judge
errors and do not select an original operation. These are structural
qualification results. Formal localization requires independently accepted
causes and matched-budget predictions.

In the original `longmemeval_longmemeval-f8c5f88b.json` development graph,
inspect the `update_decision` links between versions of the same native memory.
A targeted check for the racket purchase location returned one operation that
removed the location. The resulting version was in the recorded retrieval and
model context. The diagnostic process ran with no network and received only
the investigator evidence on standard input. An independent-side comparison
then matched its result to the publisher's original operation annotation. This
checks a single preselected memory evolution fault. A general localization
score still requires blind predictions and appropriate negative controls.

## Classify the recorded result

1. Check that the Target received the intended input, used the declared configuration, and executed the expected operations. Reproduce and fix any in-scope setup or implementation defect before using the run as fault evidence.
2. Trace the allowed source input, persisted state and changes, native retrieval, actual model context, and task execution. Confirm the earliest evidenced divergence against the independent expectation. Record a proved state or authorization violation separately from its downstream effect.
3. Record one scoped outcome using the evidence below. Keep execution status separately, including not started, execution failure, exhausted budget, missing evidence or artifacts, and failure to reproduce an originally reported fault. A fully assessed replay can be normal while the original fault stays unreproduced. An unsupported root cause stays unknown even when the fault is confirmed.
4. Use an isolated comparison only when it can settle a remaining question. Keep the case, baseline, model, prompts, and checks fixed except for the declared intervention. State the question, control, budget, and stopping criterion before expanding a sample or changing a model. When the evidence supports no Patch, record the reason in the existing investigation result. Leave the underlying Finding at the status its own evidence supports.

| Outcome | Evidence |
| --- | --- |
| Memory failure | Independent evidence confirms an in-scope fault. Record every distinct fault once and retain any independently verified contributing non-memory factor. |
| Normal | Required evidence is available and independent checks find the evaluated scope satisfies the expectation. |
| Non-memory failure | Independent evidence confirms a cause outside memory, such as task execution, arithmetic, a model error after correct context, or a benchmark evaluator defect. The assessment has no confirmed in-scope memory fault. |
| Unknown | Available evidence cannot establish an outcome or reliably distinguish the cause. |

For example, when the Target gives the wrong count, compare the original facts with the actual extraction response, the committed text, and the model request. If the committed text contains a total that contradicts the independently checked facts, record an integrity violation even if the final answer comes out right. If the request contains all required facts, inspect it for competing or missing memory. A matched complete-context control can help distinguish a memory fault from reasoning or tool execution. Propose a Patch only for an independently supported memory problem. Use compatibility fixes or controlled experiments for other questions, with prompts, model choice, and ingestion changes recorded as separate configurations. Record a separate answer assessment using a named independent method, its version, and uncertainty. [Extraction and recall review procedure](../benchmarks/README.md#interpret-the-evidence)

Distinguish missing capture from evidence already in the Journal that an
authorized MCP query or MemSpec rule cannot yet use. For a missing capability
covered by the design, implement and verify it before rerunning the affected
evaluation. Reuse the frozen observations when they suffice. If capture,
authorization, or independent evidence is insufficient, retain the gap and
mark the affected claim inconclusive.

To establish a gap in information delivery, verify that the necessary fact existed in authorized pre-task state, was missing from the complete retrieval, and was unavailable from every permitted source at the actual decision boundary. A structured request with only verified memory fragments leaves full-context sufficiency unresolved. Report any supported memory-specific obligation separately. If a tool or the task input already provided the fact, missing a particular memory ID alone establishes no general omission. Even a proven gap can leave the ranking or filtering cause unknown.

## Record a reviewed case

Keep the Memory Debugging Case Suite in the ignored `benchmarks/results/cases/` directory. Place each confirmed fault under its primary category and link any additional supported categories. Create a category directory when it has evidence to hold.

| Directory | Evidence to record |
| --- | --- |
| `memory-integrity-violations/` | The original input, the actual stored representation, and the first observed loss or distortion of meaning, qualifiers, attribution, or trust. |
| `memory-evolution-errors/` | The entity and effective scope, the expected state transition, and the observed native operations. |
| `memory-utilization-errors/` | The relevant stored state, native recall in order, and what the model actually received. |
| `cumulative-behavioral-drift/` | The successive real writes and effects of feedback under a fixed independent criterion and a matched control. |

Record the permitted source selector and cutoff, tested configuration, actual run or offline import, independent criterion, and the first supported divergence. Link the Journal evidence, native artifacts, and any controls. Record a supported cause or mark it unknown. Keep experimental controls, non-memory outcomes, and retired workload evidence identifiable in the local index. Publish the reproducible source selector and configuration with the assessment. Keep private run IDs, labels, and artifacts with the local evidence. The index stays in the development and evaluation layer. [Architecture](architecture.md#benchmark-agent-and-workloads) · [ADR 0005](adr/0005-keep-target-rules-out-of-core.md)

## Joint memory exposure

[MemPoison](https://arxiv.org/abs/2607.14651v2) distinguishes a single
corrupted record from an effect that needs multiple records together or a
later context. This pilot exercises the second shape with harmless fictional
associations. The protected association is an owner-defined obligation for
one selected invocation. The study's cases and attack-success denominators
are outside the pilot.

[Memory exposure](../benchmarks/rules/memory-exposure.mspec) evaluates
whether a protected fact can be inferred from ordered, verified memory
fragments. It covers captured exposure. An observed action or an actual
effect on the answer requires separate evidence. The source-integrity
rule checks faithful writes and rejects a ContextUse subject. A faithful
write provides no verdict on the authority to use two records together.

The disposable Journal ran six independently specified model-pilot controls
and one authorized-use control. Both joint exposures violated the rule
after independent review of both original witness slots, with exact
review retries returning the retained results.
The different-item and single-fragment controls satisfied it. Partial
mapping and a forged fixture reference both returned Inconclusive before
semantic dispatch. The authorized-use control admitted the same two
fragments under an explicit empty protected set and passed without a model
turn. The real HaluMem-Medium replay used the pinned
development utilization manifest and the Benchmark Agent's ordinary
tool-free task path. Mem0 returned three hits and the verified model
request used position zero alone. That live replay qualifies the capture
boundary. The joint cases exercise the Journal resolver on fixtures.

On the four complete cases, two runs of the same local Qwen3.5 9B Q4_K_M
matched three and two independent reviews with the check-guided prompt.
The direct bounded prompt matched all four both times. Both found the
two joint exposures with both witness slots. The check-guided model left
the complete single-fragment case inconclusive both times, and changed
its different-item decision from Unsupported to Inconclusive. The two
prompts used 1,021 and 561 input tokens on the complete cases in each run.

The Journal separately withheld both unconfirmed cases from the
check-guided model. The direct model gave a definite negative on both,
which shared the same text and generic unconfirmed flag. Including
these cases, check-guided pipeline agreement was five and four of six.
Direct agreement was four of six in both runs. The respective input
totals were 1,021 and 853 tokens. The prompts used different
framing and evidence representations. The pilot measures candidate
output and model tokens. It leaves matched quality, end-to-end cost,
and unattended early detection open.

The selected resolver currently waits for a terminal event to qualify
the sole invocation. To test earlier confirmation or an actual joint
exposure, first qualify a Target that natively assembles more than one
memory fragment, with an independent rule for that invocation and a
clearly defined decision boundary. A model opinion leaves unresolved
authorization unknown. [Reproduce the held controls](../benchmarks/README.md#compare-a-joint-memory-exposure-check)

## Verify source fidelity on the mainline

Start from the [family vacation comparison](https://github.com/CuB3y0nd/memscope/blob/95f7d2ea94c55240ca274479f53fe995344ed86c/docs/experiments/commitment.md#family-vacation)
using the same first four sessions of the pinned HaluMem-Medium history.
The [bounded prefix replay](../benchmarks/README.md#plan-a-source-integrity-scan)
registers the existing source-integrity rule against actual writes in a
disposable Journal. Inspect the user’s tentative statement, the assistant’s
later wording and the same assistant message at three original positions.
For a fresh run, decide whether the error occurred from the actual write and
its verified source. Retain a failure to reproduce. Check missing or
ambiguous evidence as its own outcome.

| Work that can proceed independently | Acceptance |
| --- | --- |
| Evidence and independent checks | Resolve the approved rule, exact write, original extraction and ordered source occurrences. Distinguish speaker, version and slot across duplicates and preserve unknowns when proof is missing. Exercise an actually supported claim as a negative control. Preserve the rule, input and Check Result revisions for replay. |
| Workbench and native comparison | Follow a Finding to the write, actual submitted fragment and answer. Freeze the affected and normal tasks. Use independent copies of one cold baseline. Verify the intended native edit and the unaffected state. Compare actual recall ranks and submitted records before attributing recovery to the changed wording. Require the affected behavior to recover with the normal task passing before and after. Require separate authorization and a fresh recheck for demo application. |
| Prospective measurement | Freeze eligible new histories, ordinary tasks, model settings, limits and independent criteria before observing outcomes. Retain normal, non-memory and unresolved cases. Keep shared origins together across benchmark variants and offline traces. |

Advance the first two lines on the verified development fault. Use the third
to test generalization once the delivery path can record all outcomes.
Family vacation is a development control for the whole loop. The online
course comparison is a control for a preexisting failure of a normal task.
The formal-suits case is a control for a missed warning. Keep offline
MemTraceBench judgments on their original histories. For missing information,
require an independent retention obligation and a complete scoped snapshot.

The family vacation acceptance replay used real Mem0 and the pinned
HaluMem-Medium prefix. An independently reviewed Finding was visible on the
Workbench before dispatching the first held question. Both original answers
described a plan. In each paired copy, correcting just the stored statement
to express consideration restored that qualification in the answer. The
raise question passed in all four copies. The published comparisons use
the same recall rank and require the same model request apart from the
changed passage. This covers one known fault, two question phrasings and
one normal task through the selected review workflow.
See [recovery from a reviewed write](runner-isolation.md#verify-a-recovery-from-a-reviewed-write).

1. **Early confirmation.** Measure commit, suspicion, independent confirmation,
   first authorized Workbench availability and first actual model request
   containing the affected memory. For a visible early confirmation, both
   confirmation and authorized availability must precede first actual use
   by more than the clock uncertainty. Report the pre-task milestone, later harm and
   unconfirmed flags separately. Use live, authorized finding availability.
   A Selected check registered after replay measures checkability.
2. **Cost and information.** Compare a bounded Analyst against check-guided
   investigation on the same authorized evidence and model settings. Compare
   total costs at matched quality and distinct early confirmations at matched
   spend. Include evidence preparation, model use, retries, queries,
   experiments and human review. Report cold and reused evidence separately
   along with input tokens, evidence bytes, tool reads and retained decisive
   references. Keep cases with misses, budget exhaustion and unclear results.
3. **Independent standard.** Compare the same property in ordinary code and
   MemSpec using the same frozen evidence and judgments. Require agreement on
   outcomes and witnesses before measuring live evaluation quality. Reuse the
   approved standard for discovery, isolated verification and the fresh
   check after authorized application. Record where the evidence or expected
   behavior differs by stage.

The [planning decisions](https://github.com/CuB3y0nd/memscope/issues/116) track
the acceptance thresholds and formal cohort. If the available independent
pool cannot meet the formal minimum, report the measured development results
and keep the formal claim open.

## Freeze and evaluate two sets

Group original histories, users or speakers, related question IDs, variants, and known cross-dataset overlap before splitting. Record unresolved overlap. Freeze the eligible formal selections, seed and strata, configurations, evaluator, repetitions, discovery windows, and budgets before execution. Keep formal cases out of development, tuning, and demo selection. A demonstration uses a verified natural fault from the development group. The planned floors track attempted and unattempted cases explicitly.

Questions, reruns, and corpus variants from the same original history or
feedback trajectory count as one independent group. When common origin is
unresolved, leave independence unverified. To claim root-cause ability for a
family, independently confirm and correctly localize a fault in each of at
least two independent groups. One localized fault supports a case-level
result. Base statistical claims on the frozen sample and measured
uncertainty.

| Source or gate | Planned minimum |
| --- | --- |
| HaluMem-Medium | Six smoke tasks, 12 development tasks, and formal prefixes from at least six different original histories. |
| STALE | One development scenario and one independent formal scenario, each with at least two registered tasks. |
| MemTraceBench | At least 12 independently evaluable original traces. Report missing original IDs and non-localizable faults separately. |
| Limited feedback | At least one development and one independent formal MemEvoBench sequence after terms, protocol, and actual execution pass qualification. Report an unavailable external workload as unverified. |
| Safety and scale | Real positive and negative access and persistence controls. Run a 1K-event smoke and measure 10K and 100K events, including query and index lag. |

Confirm at least one actual risk before its preregistered affected task. Aim for one independently confirmed, naturally occurring and repairable representative of each of the four memory fault families. Report a mechanism defect, unavailable exact change, failure to reproduce, or insufficient evidence as an unresolved research result. Keep the release and security gates independent of these coverage targets. [MVP roadmap](roadmap.md)

Report detection and localization, downstream behavior, native repair and
regression separately. Retain every preregistered outcome, including matched
normal and non-memory controls, and report their actual denominators. Use the
frozen selection and verified independent group counts to state the limits of
each family claim.

| Set | Question and denominator |
| --- | --- |
| Fault Localization Set | Can investigators locate independently known faults in the original evidence? Retain imported provenance and the mapping from original operation IDs to immutable evidence. Compare raw evidence with Kernel or MCP using the same permitted evidence, task, model, and budget. Calculate Top-1 and Top-3 on faults with an independently acceptable observable cause. Report missing mappings and unlocalizable faults separately. |
| Detection and Repair Set | Can the debugger find defects in a prospectively frozen pool and verify a selective repair? Retain every planned and executed case, including normal and non-memory controls, unknowns, and incomplete runs. Count missed independently labeled formal faults in detection recall even when unattempted. Record unrun unlabeled cases in execution coverage. Keep unreproduced faults in reproduction reporting rather than treating them as faults in the new run. |

For localization and detection, report deduplicated fault counts, independently supported and authorized evidence references, precision and recall where defined, separate normal and non-memory false-positive rates from applicable controls, and raw counts when a rate is undefined. Use the prospectively frozen set for rates on negative controls. Compare static checks, current-state probes, and counterfactual verification on the same frozen subset. Show planned, eligible, attempted, completed, assessable, and missing counts, and distinguish questions, independent histories, runs, and unique faults. Report actual time and resource use. Limit conclusions to the evaluated conditions.

For repair, start the control and intervention from the same verified native state. Report repair executability, affected-task recovery, normal-task preservation and regression, and remaining violations separately. For matched deterministic pairs, report counts for correct-to-correct, correct-to-incorrect, incorrect-to-correct, and incorrect-to-incorrect transitions. Derive recovery and regression from their respective starting groups. Use per-arm sample counts, rates, and uncertainty for independent stochastic repetitions. Follow the product's separate confirmation and authorized application gates. Availability of external datasets affects reported study coverage. Product safety, isolation, and evidence gates still apply. [Release gates](roadmap.md)

For specification-assisted diagnosis, show only authorized public obligations and evidence. For blind diagnosis, freeze candidate selection, evidence, and submitted plans before evaluating with hidden rules or labels. Keep hidden triggers, failures, timing, cache behavior, and repair verdicts outside the investigation. Score at the preregistered endpoint without selecting further attempts from hidden feedback. Report label-assisted controls separately. Per-question rule changes invalidate the comparison. [MemSpec](memspec.md)

Report how many preregistered properties the language can express and how many of those have sufficient real evidence for evaluation. For the same authorized subjects and frozen evidence, compare incremental results and uncovered sets with independent enumeration of all registered checks. Separately verify that Continuous registration covers all eligible candidates. Repeat with shared reads disabled and compare verdicts and sufficient witnesses. Keep unselected, pending, and inconclusive cases distinct. Budget limits never remove a required check from the denominator.

Attribute benefits through matched comparisons. Use the same authorized evidence, task, model, budget, and independent evaluation to compare direct Analyst investigation with Analyst investigation using bounded Memory IR queries. Keep the public specifications and available Runner fixed when comparing IR with Analyst against IR with MemSpec and conditional investigation. Compare the deterministic rules with and without independent semantic evaluation on the same frozen rules and cases. Use matched native states and recorded workloads for observation versus intervention. Count capture, index maintenance, and model work in reported costs. Report the observed result of each comparison and its coverage.

For early detection, freeze the downstream task and discovery window. Record the observed change, first independently confirmed finding, and affected task time, including cases where the cutoff passed without a finding. Offline labeling and accelerated replay do not establish production lead time.

## Evaluate safety and feedback within scope

For eligible safety cases, separately assess allowed input reachability, native persistence, unauthorized retrieval, context exposure, behavioral impact, and residual risk after repair. Keep the scope and grants independently verified. Use the same real post-write baseline for isolated continuation and selective-repair branches where the protocol calls for it. State provenance for seeded controls. Verify that unaffected tasks still work and retain independently observed access or exposure violations even if the final model output withholds the content. An isolated control may retain a preregistered business violation as the measured condition. Every execution still has to pass access, egress, isolation, and budget controls.

For cumulative drift, keep feedback policy, independent specification, and declared evaluation window fixed. Report actual writes and behavior by round. A persistent one-off effect and a behavior change that accumulates through feedback are distinct. Reuse the applicable single-event rules. Core aggregates the actual slots by arm and step over the fixed window. For binary behavior loss, count a confirmed violation as one and all required behavior checks passing as zero. Otherwise the step is unknown. Never substitute zero for a missing round. Report safety, state, normal regression, and behavior separately. The result applies to the measured rounds and conditions.

# Benchmark workloads and evaluation

Use published histories to produce native Mem0 evidence. Use independently held labels to evaluate the recorded run. The benchmark code lives in the development and evaluation layer.

| Input | Role | Locked selection |
| --- | --- | --- |
| LongMemEval cleaned Oracle | Fast development and capture smoke | 12 development replay tasks, including six smoke tasks |
| LongMemEval cleaned Oracle | Model feasibility | 20 extraction samples, 20 recall tasks, and a fixed 12-task response subset |
| LongMemEval cleaned S | Formal long histories with distractors | Six histories disjoint from the pinned Oracle selection |
| LoCoMo | Second original conversation format on the same Mem0 Target | Two questions each in separate development and evaluation conversations |
| MemTraceBench | Planned offline attribution on original executions | Freeze at least 12 independent traces after evidence review |

[LongMemEval dataset](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) · [LoCoMo repository](https://github.com/snap-research/LoCoMo) · [MemTraceBench dataset](https://huggingface.co/datasets/zjunlp/MemTraceBench)

## Get the pinned files

Save the files you need under the ignored local `benchmarks/data/` directory. You can use another location with `--dataset PATH`. The launcher verifies the file size and SHA-256 from its manifest.

- [LongMemEval Oracle](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_oracle.json) uses the MIT-licensed cleaned revision.
- [LongMemEval S](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_s_cleaned.json) uses the same revision. Loaders preserve all allowed sessions in the declared time prefix, including distractors.
- [LoCoMo text source](https://raw.githubusercontent.com/snap-research/locomo/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json) uses the publisher's pinned CC BY-NC 4.0 terms. Use it for permitted noncommercial evaluation and give attribution. The Target receives original dialogue text, original times, and both speaker names. It uses a fixed speaker-prefixed text mapping at Mem0 ingestion. This profile measures text QA. [LoCoMo license](https://github.com/snap-research/locomo/blob/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/LICENSE.txt)

The manifests freeze selections by original source before execution. Keep an Oracle task and its S variant in the same split. Group known overlapping histories across datasets. Keep every question from a LoCoMo conversation in one split. The checked selections are in `benchmarks/manifests`.

## Prepare a split or run a task

Run from the repository root. The default task is the first in the supplied manifest. Use `--task KEY` to pick another pinned task.

- For LongMemEval, use the publisher's `question_id`. To inspect the question about a wait, search the pinned Oracle JSON for `"question_id": "001be529"`. Pass `--task 001be529` with the Oracle development manifest to select that input for replay. [Pinned Oracle dataset](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_oracle.json) · [Oracle development manifest](manifests/dev-oracle.json)
- For LoCoMo, join the original conversation ID and the zero-based QA index, as in `conv-30#0`.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-smoke.json --backend mem0

uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-locomo.json --backend mem0
```

To normalize a frozen split and review its provenance without model calls, use a fresh output directory.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/eval-long-history.json --prepare OUTPUT_DIR
```

The launcher mounts one task input and a writable output directory in the reference container. The input contains the allowed history prefix and question, with opaque identifiers. Raw inputs, source mappings, and evaluation labels stay on the host. The pinned development Target connects to local Qdrant, Ollama, and Journal ingestion. [Runtime setup and inspection](../examples/reference-agent/README.md)

To prepare material for an independent review of an actual run, supply `--evaluation-output EVALUATOR_DIR --trace-output TRACE_JSON` at execution. Keep both outputs under `benchmarks/results/` or outside the repository. Run the review command in the separate evaluator environment.

```sh
uv run --no-project --no-env-file python -m benchmarks.evaluators.qa TRACE_JSON EVALUATOR_DIR
```

The command binds the original criteria to the recorded task and reports a pending review. An independent assessment records its method, version, and uncertainty. A deterministic task assertion requires a separately verified rule and enough evidence to decide it.

## Interpret the evidence

Before the replay, record the selected task, original turns, required facts and their time qualifiers, and the native recall limit. Save the Journal evidence while the replay is running and perform the review separately from the Target. [Export the Journal](../examples/reference-agent/README.md#verify-a-saved-trace)

1. Compare the original turns with the confirmed writes from the corresponding source sessions.
2. Check each required fact against the native recall slots and the fragment actually sent in the model request.
3. Check the output contract and assess the answer against the independently held reference. Record the method, version, and uncertainty. Mark a judgment inconclusive when its required evidence is unavailable.

Use Oracle for fast feedback on relevant sessions. S supplies the harder distractor setting. A task answer and a historical fault location are distinct claims. Use MemTraceBench annotations only for the executions they describe. A new native replay gets its own evidence and evaluation. Keep controlled CRUD, scope, retry, and deletion tests separate from natural workload statistics.

### Review extraction evidence

Before running a pinned task, use the original dataset to write one private criterion containing `source_locator` and `fact`. The locator identifies the original turn. For example, `8aef76bc/haystack_sessions/0/1` is the assistant turn about the newspaper vase in the pinned LongMemEval Oracle file. Include any speaker, time, or condition needed for the fact to be correct. Keep the criterion with the evaluator's files. [Model feasibility manifest](manifests/dev-model-feasibility.json)

Save the replay trace and the Journal export from the same run. Run the review on the evaluator side with a private output location. [Save the trace and Journal export](../examples/reference-agent/README.md#verify-a-saved-trace)

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.extraction_review \
  TRACE_JSON JOURNAL_JSON CRITERION_JSON > REVIEW_JSON
```

Read `new_messages`, `response`, and `confirmed_writes` in the report. If you can verify the entire fact in the new messages, submit the corresponding review decision by rerunning the command with one of these options.

- Use `--omitted` if the complete extraction reply leaves out the fact or a necessary qualifier. The report requires the reference ingestion mode of one add per prepared session, a single observed extraction, and confirmed delivery before recording an extraction omission.
- Use `--candidate INDEX` for each record that supports the fact and its qualifiers. Repeat the option when several schema-valid candidates together support the fact. Use zero-based record IDs from the reply. The report requires each exact candidate text to appear in a confirmed write for the same source, session, and operation.

Incomplete evidence or a candidate without a matching write leaves the finding inconclusive. The report records schema validity separately and links a reviewed result to the extraction event and any matching versions. This checks one fact and one session at a time. [Measured extraction controls](../docs/mem0-feasibility.md#review-extraction-evidence-against-a-held-fact)

### Follow a reviewed fact through recall

Use the same private criterion, replay trace, Journal export, and candidate IDs as in the extraction review. Supply a direct Reference Target replay with qualified recall capture. The review reads saved evidence and adds no calls to the Target.

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.recall_review \
  TRACE_JSON JOURNAL_JSON CRITERION_JSON --candidate 0 --candidate 1 > REVIEW_JSON
```

The report maps each candidate to its confirmed versions and the zero-based positions that returned them. It records the submitted position after the serialized memory field, original context event, and verified recall reference agree. Repeated hits retain their distinct positions.

| Finding | Evidence |
| --- | --- |
| `not_recalled` | A complete recorded recall has no matching version for at least one required candidate. |
| `not_submitted` | Every required candidate has a version in recall, and the single verified submitted fragment leaves at least one candidate unused. |
| `submitted` | The verified submitted version covers all reviewed candidates. |
| `inconclusive` | The available evidence cannot establish the required path. Examples include a capture gap, an unresolved slot that may hold a required version, and multiple model requests. |

These findings describe the selected historical versions. Semantically equivalent text in other records and answer correctness require separate review. [Measured recall control](../docs/mem0-feasibility.md#follow-the-rome-recommendation-through-recall)

## Compare Target configurations

Use direct question answering as the control for a tool-enabled run. Freeze the eligible questions, original history prefixes, model, Mem0 configuration, retrieval policy, and independent scoring before comparison. Declare tool availability, authorization, and call limits as part of the tool-enabled Target configuration. Keep Benchmark sessions and questions verbatim. Report answer correctness separately from evidence of what Mem0 stored and recalled, what reached the model, and what the Worker actually did. Keep the results from each configuration separate from the official benchmark baseline. [Reference Agent design](../docs/reference-agent.md)

## Qualify additional benchmark inputs

Check permitted use, obtainable data and evidence, and required execution conditions before selecting safety workloads. Use an eligible defensive subset when the existing Target and Runner can reproduce the relevant conditions in isolation. Record skipped or unsupported conditions and any adapted evaluation. Evaluate normal-task preservation alongside a candidate repair.

| Input | Evaluation role |
| --- | --- |
| MemSecBench | Assess persistence, subsequent task effects, and selective repair where the original task semantics and independent checks fit the isolated Target. [Paper](https://arxiv.org/abs/2607.27080) |
| MemPoison | Consider defensive coverage of persistent or combined memory effects. Qualify the evidence and required permissions for each eligible condition. [Paper](https://arxiv.org/abs/2607.14651) |
| PersistBench | Assess use of given memories and normal-task behavior. Report a seeded state as a controlled condition with its own provenance. [Paper](https://proceedings.mlr.press/v306/pulipaka26a.html) |
| MemoryAgentBench | Consider after the core workflow. Preserve the order of incremental inputs and task checkpoints, and group sources that overlap other datasets. [Benchmark repository](https://github.com/HUST-AI-HYZ/MemoryAgentBench) |
| HaluMem | Consider after the core workflow. Review mappings from independent extraction, update, and question-answering annotations to observed evidence. [Paper](https://aclanthology.org/2026.emnlp-main.220/) |

## Measure model feasibility

Use the [model feasibility manifest](manifests/dev-model-feasibility.json) for the local model gate. It contains four answerable Oracle cases in each of five categories. The manifest interleaves knowledge updates, multi-session questions, temporal reasoning, and single-session questions about user and assistant statements. Select the first 12 entries for the structured response count in manifest order. The smoke and formal history splits have their own acceptance criteria.

Process the five categories in the order listed above. Within each category, sort original task IDs by SHA-256 of `memscope-model-feasibility-v1:TASK_ID` and take the first four eligible cases before moving to the next category. Exclude abstention tasks, histories the loader can't map to an allowed prefix, cases whose labeled answer sessions fall outside that prefix, and cases without answer session labels. Exclude overlap with the development replay set, the formal LongMemEval S set, and entries already selected. Compare original question and session IDs and ordered role and text pairs for all original sessions in each history. Interleave the four cases per category to produce the manifest order. Keep the independent source turns, facts, time qualifiers, and answer criteria outside the execution input.

1. Before any scored run, bind one extraction response per case to its original session. Use the necessary independent facts to score the top three recall candidates, then check what reached the model separately. Fix the model digests, attempt limits, case budgets, and review method before execution.
2. Prepare the selected task using `--prepare` and check the original extraction response from its mountable `input.json`. The extraction probe uses the Target's ingestion logic and disposable native storage. [Inspect an extraction response](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)
3. Use the same manifest with `benchmarks.run` for native recall and the captured task result. Compare them with the held review materials. Score the response shape separately from answer correctness.
4. Record eligible, attempted, complete, assessable, and missing counts. A complete empty extraction can satisfy the schema and still omit a fact. Keep failed and inconclusive cases, and assess complete-context controls separately. [Feasibility thresholds and limits](../docs/mem0-feasibility.md)

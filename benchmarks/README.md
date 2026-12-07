# Benchmark workloads and evaluation

Use published histories to produce native Mem0 evidence. Use independently held labels to evaluate the recorded run. The benchmark code lives in the development and evaluation layer.

| Input | Role | Locked selection |
| --- | --- | --- |
| LongMemEval cleaned Oracle | Fast development and capture smoke | Six smoke tasks and 12 development tasks in total |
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

Run from the repository root. The default task is the first in the supplied manifest. Use `--task KEY` to pick another pinned task. For LoCoMo, the key joins the original conversation ID and zero-based QA index, as in `conv-30#0`.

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

The launcher mounts one task input and a writable output directory in the reference container. The input contains the allowed history prefix and question, with opaque identifiers. Raw inputs, source mappings, and evaluation labels stay on the host. The pinned development Target connects to local Qdrant, Ollama, and Journal ingestion. [Runtime setup and inspection](../examples/conversation-agent/README.md)

To prepare material for an independent review of an actual run, supply `--evaluation-output EVALUATOR_DIR --trace-output TRACE_JSON` at execution. Keep both outputs under `benchmarks/results/` or outside the repository. Run the review command in the separate evaluator environment.

```sh
uv run --no-project --no-env-file python -m benchmarks.evaluators.qa TRACE_JSON EVALUATOR_DIR
```

The command binds the original criteria to the recorded task and reports a pending review. An independent assessment records its method, version, and uncertainty. A deterministic task assertion requires a separately verified rule and enough evidence to decide it.

## Interpret the evidence

Before the replay, record the selected task, original turns, required facts and their time qualifiers, and the native recall limit. Save the Journal evidence while the replay is running and perform the review separately from the Target. [Export the Journal](../examples/conversation-agent/README.md#verify-a-saved-trace)

1. Compare the original turns with the confirmed writes from the corresponding source sessions.
2. Check each required fact against the native recall slots and the fragment actually sent in the model request.
3. Check the output contract and assess the answer against the independently held reference. Record the method, version, and uncertainty. Mark a judgment inconclusive when its required evidence is unavailable.

Use Oracle for fast feedback on relevant sessions. S supplies the harder distractor setting. A task answer and a historical fault location are distinct claims. Use MemTraceBench annotations only for the executions they describe. A new native replay gets its own evidence and evaluation. Keep controlled CRUD, scope, retry, and deletion tests separate from natural workload statistics.

Verify use terms, evidence availability, and native execution conditions before enabling external safety benchmarks. Track MemSecBench, MemPoison, and PersistBench in feasibility work. Evaluate normal-task preservation alongside a candidate repair. [Development status](../docs/development.md)

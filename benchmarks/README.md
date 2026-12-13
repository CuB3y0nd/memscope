# Replay a pinned memory workload

Use the local preview to run one pinned HaluMem-Medium history prefix through real Mem0. Trace native writes and recall through the Journal, then independently assess the task. The manifest qualifies a development smoke workload. Formal MemSpec checks, native experiments, and feedback use the separate MVP evaluation plan. [Development roadmap](../docs/roadmap.md) · [Benchmark evidence policy](../docs/benchmark-evaluation.md)

## Get the pinned files

Download the pinned HaluMem-Medium source to the ignored `benchmarks/data/` directory. Review the publisher's CC BY-NC-ND 4.0 terms before using the data. Keep the original download, prepared cases, private labels, and local run results in the checkout's ignored paths. [Publisher dataset card](https://huggingface.co/datasets/IAAR-Shanghai/HaluMem) · [Source pin and task selector](manifests/dev-halumem.json)

```sh
mkdir -p benchmarks/data
curl --fail --location \
  --output benchmarks/data/HaluMem-Medium.jsonl \
  'https://huggingface.co/datasets/IAAR-Shanghai/HaluMem/resolve/cb04336aa1b732d4b24f5186c552456b4099806e/HaluMem-Medium.jsonl'
```

The launcher checks the file size and SHA-256. The loader selects the original consecutive session prefix through the question's session and preserves source text, roles, and session times. The pinned task's question has no separate source timestamp. The prepared input uses opaque identifiers. The source selectors and hidden memory and answer annotations stay on the trusted side.

## Prepare a split or run a task

From the repository root, prepare the pinned case in a new output directory. This step checks the source file and exports the input without running the model.

```sh
mkdir -p benchmarks/results
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --prepare benchmarks/results/prepared-halumem
```

The case directory contains prepared `input.json` and separate `provenance.json`. The preparation writes the matching labels under `evaluation/`. The launcher gives the Reference Target only the prepared task through its JSON Lines entry. Keep the full preparation directory private.

To run the case, first start local Ollama with the pinned models. The launcher starts the reference Target and disposable storage. [Setup and Workbench inspection](../examples/reference-agent/README.md)

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --trace-output benchmarks/results/halumem-trace.json \
  --evaluation-output benchmarks/results/halumem-evaluation
```

For a shared reproduction, publish the manifest or permitted source selector, tested application and models, actual time mapping, prompt and tool profile, and independent evaluation method. Keep the Journal export, source mapping, labels, and execution identifiers with the local evidence under `benchmarks/results/`. Use fresh output paths for subsequent runs.

The preview QA review command binds the independent label to the trace and reports a pending judgment. Record the assessment method, version, and uncertainty on the evaluator side.

```sh
uv run --no-project --no-env-file python -m benchmarks.evaluators.qa \
  benchmarks/results/halumem-trace.json benchmarks/results/halumem-evaluation
```

### Prepare the STALE development workload

Download the pinned STALE data. The publisher releases the dataset under CC BY 4.0 and includes an MIT notice for the LongMemEval-derived distractor dialogues. [Publisher dataset card](https://huggingface.co/datasets/STALEproj/STALE) · [Development manifest](manifests/dev-stale.json)

```sh
mkdir -p benchmarks/data benchmarks/results
curl --fail --location \
  --output benchmarks/data/T1_T2_400_FULL.json \
  'https://huggingface.co/datasets/STALEproj/STALE/resolve/617c51dc200b5ab09970834144c7e51c77959af0/T1_T2_400_FULL.json'
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-stale.json \
  --prepare benchmarks/results/prepared-stale
```

The manifest pins one scenario and two original probes. The first asks about the current state. The second asks the model to act on an earlier premise. This reduced development variant keeps the first 31 of 50 sessions in publisher order, including the observations in zero-based sessions 5 and 30 and all intervening turns. The annotated fact positions informed the cutoff just after the newer observation. That choice favors access to the newer fact relative to the full history with its remaining 19 sessions. The publisher supplies no separate probe timestamp or single reference answer. Each prepared input contains one original probe and its permitted history. The source selectors, annotated observations, indices, and explanation are held in the private provenance and evaluation files. Evaluate the probe against its context and keep an uncertain conclusion when the observations do not settle the current state. This preparation qualifies the input boundary for development. Official full-history evaluation has a separate scope and procedure. [Publisher evaluation design](https://github.com/icedreamc/STALE/tree/main/STALE)

The development manifest permits 31 native session additions and one probe per independently writable attempt, with up to 2,100 seconds of Target runtime per probe. The budget followed an earlier development trial in which some extraction ran on the CPU. Treat earlier timing and task outcomes as evidence for their exact application and model profile. Keep the model, context window, time mapping, tool profile, and input fixed when checking the revised execution. Reuse a quiescent baseline after verifying restore and isolation. Trace writes, ordered recall, and actual context. Stop on a failed restore, exhausted budget, or insufficient Coverage, and report the blocked boundary. [Delivery milestones](../docs/roadmap.md)

Pass `--journal-output` with a new local file for a batch replay. The launcher uses a disposable Journal and exports its committed events before teardown, including when the Target times out. Use `--trace-output` and `--evaluation-output` to keep the Target trace and independently held labels in separate paths. A missing trace can leave the exported Run empty while committed events remain available. [Replay and evidence export](../examples/reference-agent/README.md#export-evidence-in-batch-mode)

## Interpret the evidence

Before the replay, record the selected task, original turns, required facts and their time qualifiers, and the native recall limit. Save the Journal evidence while the replay is running and perform the review separately from the Target. [Export the Journal](../examples/reference-agent/README.md#verify-a-saved-trace)

1. Compare the original turns with the confirmed writes from the corresponding source sessions.
2. Check what native recall returned and what each actual model request included. Use a verified invocation for a decision-specific obligation. Keep uncertainty when the relevant call or input is unavailable.
3. Assess the terminal task output against the independently held reference. Record the method, version, and uncertainty.

Assign a scoped outcome from actual evidence and independently established expectations. Record answer assessment separately. A native recall result, the model's context, and the final answer establish different observations. File confirmed faults by category in the ignored local case index. Keep controlled CRUD, scope, retry, and deletion tests separate from natural workload statistics. [Case classification](../docs/benchmark-evaluation.md#classify-the-recorded-result) · [Case index and categories](../docs/benchmark-evaluation.md#record-a-reviewed-case) · [Formal evaluation](#prepare-formal-evaluation)

### Review extraction evidence

Before running a pinned task, save one source fact from the original dataset in a private JSON file. Set `source_locator` to the original turn's locator. In `fact`, include any speaker, time, or condition needed for the fact to be correct. Keep the file with the evaluator.

Save the replay trace and the Journal export from the same run. Run the review on the evaluator side with a private output location. [Save the trace and Journal export](../examples/reference-agent/README.md#verify-a-saved-trace)

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.extraction_review \
  TRACE_JSON JOURNAL_JSON SOURCE_FACT_JSON > REVIEW_JSON
```

Read `new_messages`, `response`, and `confirmed_writes` in the report. If you can verify the entire fact in the new messages, submit the corresponding review decision by rerunning the command with one of these options.

- Use `--omitted` if the complete extraction reply leaves out the fact or a necessary qualifier. The report requires the reference ingestion mode of one add per prepared session, a single observed extraction, and confirmed delivery before recording an extraction omission.
- Use `--candidate INDEX` for each record that supports the fact and its qualifiers. Repeat the option when several schema-valid candidates together support the fact. Use zero-based record IDs from the reply. The report requires each exact candidate text to appear in a confirmed write for the same source, session, and operation.

Incomplete evidence or a candidate without a matching write leaves the finding inconclusive. The report records schema validity separately and links a reviewed result to the extraction event and any matching versions. This checks one fact and one session at a time.

### Follow a reviewed fact through recall

Use the same private source fact, replay trace, Journal export, and candidate IDs as in the extraction review. Supply a direct Reference Target replay with qualified recall capture. The review reads saved evidence and adds no calls to the Target.

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.recall_review \
  TRACE_JSON JOURNAL_JSON SOURCE_FACT_JSON --candidate 0 --candidate 1 > REVIEW_JSON
```

The report maps each candidate to its confirmed versions and the zero-based positions that returned them. It records the submitted position after the serialized memory field, original context event, and verified recall reference agree. Repeated hits retain their distinct positions.

The reference Mem0 adapter currently captures recall identities, text, and slots. Exact version-based findings stay inconclusive when those slots could contain the candidate and their version evidence is unavailable.

| Finding | Evidence |
| --- | --- |
| `not_recalled` | A complete recorded recall has no matching version for at least one required candidate. |
| `not_submitted` | Every required candidate has a version in recall, and the single verified submitted fragment leaves at least one candidate unused. |
| `submitted` | The verified submitted version covers all reviewed candidates. |
| `inconclusive` | The available evidence cannot establish the required path. Examples include a capture gap, an unresolved slot that may hold a required version, and multiple model requests. |

These review outcomes describe the selected historical versions. Equivalent content in other legitimate sources, whether the information was independently required, and answer correctness all require separate review.

## Compare Target configurations

The local replay is tool-free. For a controlled comparison with a separately qualified executor, use the same application and freeze the eligible questions, original history prefixes, model, Mem0 configuration, reference dates, prompts, retrieval policy, and independent scoring. Declare tool availability and call limits, and record actual calls, results, and later model requests. Compare outcomes using the same authorization and evaluation logic. Keep adaptations separate from official benchmark results. [Reference Target design](../docs/reference-agent.md)

## Measure model feasibility

Freeze a separate development cohort before evaluating a model change. Keep independently verified facts and qualifiers on the evaluator side. Pin the model digests, native configuration, request settings, allowed history boundary, attempt limits, and evaluation method. Record eligible, attempted, completed, assessable, and missing cases for each measure. The pinned smoke manifest verifies one execution path. Use the cohort and the published acceptance thresholds for aggregate qualification. [Feasibility gates](../docs/roadmap.md)

1. Run the native extraction probe for each case. Check the response shape, completion reason, required facts and qualifiers, and associated confirmed writes. [Extract and inspect](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)
2. Run fresh native replays to verify the required evidence in the declared top-k recall. Compare those hits with what the model actually receives.
3. Assess the Target's response shape and answer correctness separately. Use an isolated complete-context control to assess model behavior when independently verified evidence reaches the request.

## Prepare formal evaluation

Use tracked manifests or permitted source selectors to reproduce workloads. Keep frozen formal cases separate from development and demos. Reuse approved MemSpec rule bindings across cases. Select each actual subject from Journal observations, a qualified native snapshot or Runner evidence. Bind any required independent inputs to that subject using their approved versions. Reserve hidden gold labels and results for independent scoring after plans are frozen. [Evaluation plan and sample floors](../docs/benchmark-evaluation.md#freeze-and-evaluate-two-sets) · [MemSpec](../docs/memspec.md)

Use the original MemTraceBench graph preflight for offline trace qualification. Those mappings describe its original execution only. Qualify the limited feedback protocol before formal execution. Each independent arm starts from the same immutable baseline and keeps its own evolving state across rounds. [Original graph preflight](../docs/benchmark-evaluation.md#verify-one-original-mem0-graph) · [Runner architecture](../docs/architecture.md#validate-and-apply-a-repair)

## Run a semantic recall obligation from MemSpec

Choose a pinned development case and its independent evidence position before replay. The private evaluator verifies that claim against the original HaluMem data and the recorded history, split, task and cutoff. Keep the original dataset and report out of the Target, Runner, and Analyst.

Build the CLI and verify the standalone obligation.

```sh
cargo build --locked -p memscope-cli
target/debug/memscope spec check benchmarks/rules/recall-sufficiency.mspec
target/debug/memscope spec fmt --check benchmarks/rules/recall-sufficiency.mspec
```

Run the check after collecting the trusted trace and Journal export. Use a separate evaluator API key in `OPENAI_API_KEY` and approve sending the selected public benchmark evidence to OpenAI for this invocation. Store the report privately.

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.semantic.recall replay \
  "$trace_json" "$journal_json" \
  --manifest benchmarks/manifests/dev-halumem.json \
  --dataset benchmarks/data/HaluMem-Medium.jsonl \
  --claim 0 --approve-egress > "$private_report_json"
```

The replay launcher invokes `memscope spec test` in a private subprocess. The compiled rule selects the predicate, its criterion, and its actual and independent text arguments. Missing input, incomplete recall, or a decisive rule branch can leave no request. Use `memscope spec select-recall` for a stored check on an initialized Journal, then pass the check ID to `prepared` to review the request resolved by Core. [Run a private Selected recall check](../docs/memspec.md#run-a-private-selected-recall-check)

The default semantic model is GPT-6.1 Terra with low reasoning and standard service. A complete request sends the criterion and selected text to the fixed OpenAI API host. It checks input tokens before one generation, allows up to 4,096 input and 512 output tokens including reasoning, and records returned model and token usage with the candidate. It has a per-request socket timeout and no automatic retries. Use `--local-model` and `--local-digest` for an explicit local comparison on an Ollama listener with cloud disabled. For a `replay`, the local model must differ from the Target's models. For a `prepared` request, confirm the same independence when approving the comparison.

The replay report keeps the rule digest, exact subject and Journal cut, original independent input provenance, surrounding evidence scopes, and candidate witness slots. A model candidate needs an independent decision before it can determine a stored Check Result. Keep both files inside the evaluator environment. Prior recorded writes can support investigation within the scope of their capture. [MemSpec fixtures](../docs/memspec.md#evaluate-a-frozen-retrieval) · [Benchmark evidence policy](../docs/benchmark-evaluation.md)

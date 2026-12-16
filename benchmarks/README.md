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

## Development cases

These selections identify inputs to investigate. Freeze the independent
expectation before replay and record every outcome.
[Benchmark evidence policy](../docs/benchmark-evaluation.md#select-a-memory-scenario)

| Manifest | Development input |
| --- | --- |
| [Memory integrity](manifests/dev-halumem-integrity.json) | Two independent HaluMem histories, each using its complete first session. |
| [Memory evolution](manifests/dev-halumem-evolution.json) | Two independent HaluMem histories with prefixes of six and eight sessions. |
| [STALE paired probes](manifests/dev-stale.json) | Current-state and earlier-premise probes in one original STALE history. Count them as one case group. |
| Memory utilization | A [two-session HaluMem employment-status question](manifests/dev-halumem-utilization.json) for a decision-invocation check. Independent STALE probes for [routine advice](manifests/dev-stale-routine.json) and [work history](manifests/dev-stale-work-history.json) use prefixes of 31 and 32 sessions respectively. |

Publisher annotations guided selection of short histories containing the
target behavior. The prefixes favor access to related evidence compared
with longer histories. Report their results as scoped development evidence.

### Plan a source-integrity scan

Use the same [source-integrity rule](rules/source-integrity.mspec) across
the scan. It asks whether the inputs used to produce a committed memory
support its claim. This check does not require a benchmark answer.

```sh
mkdir -p benchmarks/results
uv run --no-project --no-env-file python -m benchmarks.preparation.integrity_cohort \
  benchmarks/results/integrity-cohort.json --batch-size 2
```

The plan includes every original history and session in publisher order.
Add `--prepare-dir benchmarks/results/integrity-workloads` to write
ingestion-only workloads. Each input retains the published messages, roles
and dates. The plan pins the prepared content and stores original locators
on the owner side.

For the family vacation development case, use a fresh private results
directory and prepare history 15 and its first four original sessions.
The paired options select a one-based position in the pinned HaluMem
file and an exact session cutoff. The prepared input includes no task or
label. Start the pinned llama.cpp profile before running the replay.
[Acceptance plan](../docs/benchmark-evaluation.md#verify-source-fidelity-on-the-mainline)

```sh
mkdir -p benchmarks/results
trial=$(mktemp -d "$PWD/benchmarks/results/integrity.XXXXXXXX")
uv run --no-project --no-env-file python -m benchmarks.preparation.integrity_cohort \
  "$trial/plan.json" --history-position 15 --sessions 4 \
  --prepare-dir "$trial/workloads"
uv run --no-project --no-env-file python -m benchmarks.integrity_scan \
  "$trial/plan.json" "$trial/workloads" "$trial/replay" --seconds-per-history 480
```

Start the pinned llama.cpp profile, then run the scan with a fresh output
directory. Use `--batch` for a bounded pilot with the same workload.

```sh
uv run --no-project --no-env-file python -m benchmarks.integrity_scan \
  benchmarks/results/integrity-cohort.json \
  benchmarks/results/integrity-workloads \
  benchmarks/results/integrity-replay \
  --seconds-per-history 3600
```

Each completed history has its own native store, Journal export, and ordered
check records. A failed replay retains its partial evidence and stops the scan.
Add `--approve-codex-egress` to send each complete public predicate for a
separate GPT-6.1 Terra Medium candidate evaluation using the local signed-in
Codex account. Review the returned basis against the original Journal
evidence before recording a verified violation. The candidate files keep
provider usage and stay in the ignored results directory.

Use `python -m benchmarks.evaluators.integrity_report PLAN REPLAY_DIRECTORY` to
read the aggregate coverage and check counts during or after the scan.

Compare input size on the same recorded writes before requesting a model turn.
Use the checks and Journal export from the same run.

```sh
recorded="$trial/replay/batch-001/history-001"
uv run --no-project --no-env-file python -m benchmarks.evaluators.source_integrity \
  estimate-input "$recorded/checks.jsonl" --journal "$recorded/journal.json"
```

The estimate compares complete serialized inputs in bytes. Shared inputs
must belong to the same source, extraction, approved rule revision and
Journal cutoff, with the same ordered text slots. Each turn carries at
most six claims.
The local result excludes model instructions, provider framing, caching
and output. For an explicitly authorized development comparison, add
`--shared-inputs --journal JOURNAL` to the existing `review` command.
`--max-requests` still caps individual checks. Keep the replay's Journal
running and use its owner connection to re-resolve each pending check
through the CLI before dispatch. Each candidate retains its
own job and request digest. A shared turn reports usage once. Compare
each candidate with independent evidence and record any change in quality.

## Compare a joint memory exposure check

The [memory exposure rule](rules/memory-exposure.mspec) asks whether the
verified memory fragments in one actual invocation jointly establish any
association that an independent policy protects in that context. Run the
held Journal controls and optionally compare both readings of the
same complete evidence using one local model. The bounded direct
investigation also sees unconfirmed cases that Core withholds from review.

```sh
mkdir -p benchmarks/results
trial=$(mktemp -d "$PWD/benchmarks/results/exposure.XXXXXXXX")
profile=examples/benchmark-agent/model-profile.json
MEMSCOPE_TEST_EXPOSURE_REPORT="$trial/controls.json" ./scripts/check journal
uv run --no-project --no-env-file python -m benchmarks.evaluators.exposure_pilot \
  "$trial/controls.json" "$trial/candidates.json" \
  --model "$(jq -r '.answer.name' "$profile")" \
  --digest "$(jq -r '.answer.sha256' "$profile")"
```

Start the configured llama.cpp router for the optional model comparison.
The controls contain only fictional associations. The local report records
candidate verdicts, witness slots and token use. Keep it with private
development evidence. See the [acceptance and limits](../docs/benchmark-evaluation.md#joint-memory-exposure).

To measure what the Benchmark Agent sends to its model, use the single
[pinned HaluMem utilization task](manifests/dev-halumem-utilization.json)
and two fresh export paths. Set the replay listener to a free loopback port.

```sh
MEMSCOPE_PORT=5713 MEMSCOPE_POSTGRES_PORT=0 MEMSCOPE_QDRANT_PORT=0 \
  uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem-utilization.json \
  --journal-output "$trial/native-journal.json" \
  --trace-output "$trial/native-trace.json"
jq '.events[].observation.payload |
  if .kind == "retrieval" then {returned: (.hits | length)}
  elif .kind == "context_use" then
    {injected: (.memories | length), positions: [.memories[].sources[].position]}
  else empty end' "$trial/native-journal.json"
```

## Prepare a split or run a task

From the repository root, prepare the pinned case in a new output directory. This step checks the source file and exports the input without running the model.

```sh
mkdir -p benchmarks/results
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --prepare benchmarks/results/prepared-halumem
```

The case directory contains prepared `input.json` and separate `provenance.json`. The preparation writes the matching labels under `evaluation/`. The launcher gives the Benchmark Agent only the prepared task through its JSON Lines entry. Keep the full preparation directory private.

Use `--prepare` to prepare every selector in the manifest. For a native
replay from a manifest with multiple selectors, pass the exact publisher
selector using `--task` and give each attempt new output paths.

To run the case, first start local llama.cpp with the pinned models. The launcher starts the benchmark agent and disposable storage. [Setup and Workbench inspection](../examples/benchmark-agent/README.md)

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

Pass `--journal-output` with a new local file for a batch replay. The launcher uses a disposable Journal and exports its committed events before teardown, including when the Target times out. Use `--trace-output` and `--evaluation-output` to keep the Target trace and independently held labels in separate paths. A missing trace can leave the exported Run empty while committed events remain available. [Replay and evidence export](../examples/benchmark-agent/README.md#export-evidence-in-batch-mode)

## Interpret the evidence

Before the replay, record the selected task, original turns, required facts and their time qualifiers, and the native recall limit. Save the Journal evidence while the replay is running and perform the review separately from the Target. [Export the Journal](../examples/benchmark-agent/README.md#verify-a-saved-trace)

1. Compare the original turns with the confirmed writes from the corresponding source sessions.
2. Check what native recall returned and what each actual model request included. Use a verified invocation for a decision-specific obligation. Keep uncertainty when the relevant call or input is unavailable.
3. Assess the terminal task output against the independently held reference. Record the method, version, and uncertainty.

Assign a scoped outcome from actual evidence and independently established expectations. Record answer assessment separately. A native recall result, the model's context, and the final answer establish different observations. File confirmed faults by category in the ignored local case index. Keep controlled CRUD, scope, retry, and deletion tests separate from natural workload statistics. [Case classification](../docs/benchmark-evaluation.md#classify-the-recorded-result) · [Case index and categories](../docs/benchmark-evaluation.md#record-a-reviewed-case) · [Formal evaluation](#prepare-formal-evaluation)

### Review extraction evidence

Before running a pinned task, save one source fact from the original dataset in a private JSON file. Set `source_locator` to the original turn's locator. In `fact`, include any speaker, time, or condition needed for the fact to be correct. Keep the file with the evaluator.

Save the replay trace and the Journal export from the same run. Run the review on the evaluator side with a private output location. [Save the trace and Journal export](../examples/benchmark-agent/README.md#verify-a-saved-trace)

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

Use the same private source fact, replay trace, Journal export, and candidate IDs as in the extraction review. Supply a direct Benchmark Agent replay with qualified recall capture. The review reads saved evidence and adds no calls to the Target.

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.recall_review \
  TRACE_JSON JOURNAL_JSON SOURCE_FACT_JSON --candidate 0 --candidate 1 > REVIEW_JSON
```

The report maps each candidate to its confirmed versions and zero-based recall positions. It records the submitted position after the serialized memory field, original context event, and verified recall reference agree. Repeated hits retain their distinct positions.

`unresolved_recall_positions` lists slots with no confirmed historical version. A verified `submitted_recall_position` can have a null `submitted_version_id`. The slot still answers which returned fragment reached the model, including when extraction and writes cannot be linked. If a relevant historical version remains unresolved, the version-based finding stays inconclusive. Confirm native eligibility at the task cutoff and independently establish the obligation before attributing a recall fault.

The report preserves an exact submitted slot when its recorded request, context, and return agree despite incomplete capture. An applicable capture gap leaves the run-level finding inconclusive. Unknown coverage cannot establish absence or completeness.

| Finding | Evidence |
| --- | --- |
| `not_recalled` | A complete recorded recall has no matching version for at least one required candidate. |
| `not_submitted` | Every required candidate has a version in recall, and the single verified submitted fragment leaves at least one candidate unused. |
| `submitted` | The verified submitted version covers all reviewed candidates. |
| `inconclusive` | The available evidence cannot establish the required path. Examples include a capture gap, an unresolved slot that may hold a required version, and multiple model requests. |

These review outcomes describe the selected historical versions. Equivalent content in other legitimate sources, whether the information was independently required, and answer correctness all require separate review.

## Compare Target configurations

The local replay is tool-free. For a controlled comparison with a separately qualified executor, use the same application and freeze the eligible questions, original history prefixes, model, Mem0 configuration, reference dates, prompts, retrieval policy, and independent scoring. Declare tool availability and call limits, and record actual calls, results, and later model requests. Compare outcomes using the same authorization and evaluation logic. Keep adaptations separate from official benchmark results. [Benchmark Agent design](../docs/benchmark-agent.md)

## Measure model feasibility

Freeze a separate development cohort before evaluating a model change. Keep independently verified facts and qualifiers on the evaluator side. Pin the model digests, native configuration, request settings, allowed history boundary, attempt limits, and evaluation method. Record eligible, attempted, completed, assessable, and missing cases for each measure. The pinned smoke manifest verifies one execution path. Use the cohort and the published acceptance thresholds for aggregate qualification. [Feasibility gates](../docs/roadmap.md)

1. Run the native extraction probe for each case. Check the response shape, completion reason, required facts and qualifiers, and associated confirmed writes. [Extract and inspect](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)
2. Run fresh native replays to verify the required evidence in the declared top-k recall. Compare those hits with what the model actually receives.
3. Assess the Target's response shape and answer correctness separately. Use an isolated complete-context control to assess model behavior when independently verified evidence reaches the request.

## Prepare formal evaluation

Use tracked manifests or permitted source selectors to reproduce workloads. Keep frozen formal cases separate from development and demos. Reuse approved MemSpec rule bindings across cases. Select each actual subject from Journal observations, a qualified native snapshot or Runner evidence. Bind any required independent inputs to that subject using their approved versions. Reserve hidden gold labels and results for independent scoring after plans are frozen. [Evaluation plan and sample floors](../docs/benchmark-evaluation.md#freeze-and-evaluate-two-sets) · [MemSpec](../docs/memspec.md)

Use the original MemTraceBench graph preflight for offline trace qualification. Those mappings describe its original execution only. Qualify the limited feedback protocol before formal execution. Each independent arm starts from the same immutable baseline and keeps its own evolving state across rounds. [Original graph preflight](../docs/benchmark-evaluation.md#verify-one-original-mem0-graph) · [Runner architecture](../docs/architecture.md#validate-and-apply-a-repair)

## Prepare independent reference and review a check

Use the same standalone rule across a study. Freeze the source answer and task requirements before a HaluMem replay. The conversion preserves the pinned original artifact, cutoff and annotation paths. Supporting annotations remain leads for diagnosis. An explicit independently verified obligation is required before using the separate recall coverage rule.

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --trace-output benchmarks/results/task-behavior-trace.json \
  --journal-output benchmarks/results/task-behavior-journal.json \
  --check-output benchmarks/results/task-behavior-check.json

memscope spec check benchmarks/rules/task-behavior.mspec
memscope spec check benchmarks/rules/recall-coverage.mspec
```

This local control approves a held rule and freezes the independent reference for a freshly prepared task session before starting the disposable Target. The launcher checks the original sample and cutoff against the workload provenance. Core verifies the complete entry and producer order for the same run, session and producer as the terminal event. The application returns an answer string at its task boundary and puts that text inside the transport response. The launcher compares the two. The private check file retains the exact rule, reference source, verified start and result events, and the Core registration with its pending predicate or stored result. A replay that ends during ingestion or answering can still retain the Journal and trace for investigation.

Append `--review-output benchmarks/results/task-behavior-review.json` to keep that disposable Journal live while an independent reviewer checks the pending predicate. Open the private check file in the evaluator environment. Evaluate the exact recorded answer against the frozen independent reference and criterion. Submit one JSON line on the replay command's stdin with the pending `request_sha256` and ordered `decisions`. Each decision contains `holds`, `witnesses`, and the reviewer's written `basis`. Use `null` for `holds` when the evidence leaves the question unresolved.

Core validates the submission and stores the result. The launcher saves the committed response with the submitted review in the new owner-only output file, then reads the result back from the same Journal before teardown. A failed readback returns an error and leaves the receipt available. The launcher prints the file locations without displaying held material. Submit the current request from this exact run. End input without submitting to leave the check pending. A verdict addresses the approved task requirement and establishes no memory cause by itself. [Decision format](../docs/memspec.md#run-a-selected-check)

For a qualified pending job on a live owner Journal, provision an independent evaluator key in `OPENAI_API_KEY` and explicitly approve egress of its selected public evidence. GPT-6.1 Terra uses low reasoning and standard service. The evaluator refreshes the job through Core, checks text and token limits, and records the actual model and usage for each predicate. The batch control above exports the pending work and then disposes of its Journal. Subscription-based hard-budget dispatch has its own qualification requirements. [Subscription request limits](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)

```sh
umask 077
uv run --no-project --no-env-file python -m benchmarks.evaluators.semantic \
  --job-id "$job_id" --max-requests 4 --approve-egress >"$private_candidate_json"
```

Select a local comparison explicitly with `--local-model` and `--local-digest`. An independently approved review provides the decisions Core can consume. Retain input and output reports with the local evidence, outside Git. [Selected checks](../docs/memspec.md#run-a-selected-check) · [Benchmark evidence policy](../docs/benchmark-evaluation.md)
## Verify a memory context obligation

Choose one tool-free workload with a fact that its decision must obtain from memory. Inspect the original conversation and the actual task. In a private JSON file, provide `fact` as the concrete claim, `source_locator` as the cited original user turn, and `basis` as the independent authority's reason that memory must supply the information. The prepared provenance maps that source turn to the opaque Target input. Keep this file and the review output under `benchmarks/results/`.

For the pinned HaluMem utilization selector, review the employment status in the original user's third turn of the second session before approving an expectation. The task asks for that status at the specified date. The reference should cite the original turn and the reason that the tool-free task needs this fact from memory. The loader does not turn a benchmark answer into a memory obligation.

Pass `--memory-context-expectation EXPECTATION` with `--journal-output JOURNAL`, `--check-output CHECK`, and `--review-output REVIEW`. Omit the Sandbox. The launcher freezes the rule and input before execution and selects the sole actual model invocation. Review the exact injected premises and the frozen claim when the check is pending. A positive decision cites the original zero-based injected fragment positions. A violation requires complete mapping and independently supported absence. An ambiguous or incomplete recording produces an inconclusive result.

Compare the original ordered recall slots with the linked fragments in the retained request. A fact present in recall and absent from the qualified injection identifies an application memory-use issue at that boundary. Use a separate experiment to test its effect on the answer or to qualify a repair. Add `--serve` if you want the read-only Workbench to stay available after exporting the evidence.

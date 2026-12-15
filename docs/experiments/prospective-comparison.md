# Test a proposed correction on independent copies

Use this owner-side procedure to test a specific change to an observed record. [Decision criteria](../memory-debugging.md#an-intervention-that-can-fail) · [First development trial](semantic-fidelity.md)

Follow the [Benchmark Agent prerequisites](../../examples/benchmark-agent/README.md#before-you-begin). Start a dedicated llama.cpp router on loopback port 8080. The comparison uses Docker, the existing application and temporary PostgreSQL Journals. Use a fresh private directory for each history. Only the `questions` and online `assess` steps use an external subscription. Both require an explicit model and prior authorization of the data and spend. The local deadline limits time, with no provider-side cost guarantee.

## Capture the source

Decide the scenario, history prefix and stopping condition before replay. This example uses the seventeenth history in the pinned public file and its complete first session. The preparation command verifies the dataset and omits QA tasks and labels. Its output is an absolute input path.

```sh
umask 077
mkdir -p benchmarks/results
trial=$(mktemp -d "$PWD/benchmarks/results/comparison.XXXXXXXX")
case_dir="$trial/history"
input=$(./scripts/check runner probe prepare "$case_dir" --history 17 --sessions 1)
./scripts/check journal --capture-history "$input" "$case_dir/origin"
```

Review `origin/journal.json`, `origin/inventory.json` and the prepared history. Check the speaker, time, original meaning, contrary evidence, actual extraction request, observed write and snapshot. A fresh run can yield different records. Stop if the relevant behavior does not occur. Retain the reason. Never seed the desired text into a natural extraction.

## Admit the intervention

The following command sends a topic and permitted background to a generator. A fresh review receives those inputs and the draft questions. Keep the hypothesis, desired outcome, native record, proposed correction and evaluator materials out of both. Inspect the wording before approval. Do not run a rejected draft or adjust wording in response to an observed answer.

```sh
model=gpt-6.1-terra
./scripts/check runner probe questions "$case_dir" --model "$model" \
  --topic "Life goals" \
  --background "I have discussed my life goals and the family background that motivates them."
```

Create a private JSON object in `$trial/proposal.json` with three string fields. Use `native_id` from the actual inventory, `content` for the faithful replacement, and `rubric` for the independent behavioral criterion. Explain what would reproduce the specific error, what the original source supports and what useful behavior the normal question must retain. Never derive the criterion from a preferred answer. The local operator makes this decision. The prototype does not authorize deployment.

```sh
./scripts/check runner probe freeze "$case_dir" --proposal "$trial/proposal.json"
plan="$case_dir/plan.json"
./scripts/check journal --prepare-repair "$plan" "$case_dir/prepared"
```

The plan retains the original body and binds the inventory, source, extraction, review, questions, edit and criterion. Preparation verifies the full native precondition, updates one disposable copy and checks the result before sealing the treatment. The original snapshot remains untouched.

## Run and review

```sh
for question in original variant; do
  ./scripts/check journal --repair-probe 8080 "$plan" "$case_dir/prepared" \
    "$question" "$case_dir/$question" || break
done
```

Each invocation restores a fresh control and treatment. The application receives a primary question and a separate normal task. The owner checks the real model requests and retains the native readback, Journal export, normal run and producer reports. A startup failure stays in its attempt directory. Preserve that evidence before any infrastructure retry with the same plan.

Inspect both pairs before online review. The evaluator sends the admitted dialogue, criterion, question and a single answer. It withholds the record, candidate, arm and previous decisions. Each unique review input has a separate receipt. Identical answers to different questions still need distinct judgments.

```sh
./scripts/check runner probe assess "$case_dir" --model "$model"
./scripts/check runner probe assess "$case_dir" --model "$model" --offline
```

The second command checks all retained decisions and the report without dispatching a model. A missing judgment or changed report fails verification. In `evaluation/report.json`, positions are zero-based within the observed search. An empty `returned_positions` means the record was outside those hits. A nonempty return with empty `submitted_positions` means the model never received that record through the verified mapping. Submission alone cannot establish behavioral influence.

Only a reproduced control distortion, a useful correction on both variants, and preserved normal answers in every arm can yield `recovered`. The primary tasks must actually exercise the selected record. Check the original source separately. A disputed interpretation remains inconclusive even when an answer changes. Keep private artifacts under the ignored results directory.

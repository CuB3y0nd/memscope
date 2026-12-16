# Test a proposed correction on independent copies

Use this owner-side procedure to test a specific change to an observed record. [Decision criteria](../memory-debugging.md#an-intervention-that-can-fail) · [First development trial](semantic-fidelity.md) · [Commitment comparison](commitment.md)

Follow the [Benchmark Agent prerequisites](../../examples/benchmark-agent/README.md#before-you-begin). Start a dedicated llama.cpp router on loopback port 8080. The comparison uses Docker, the existing application and temporary PostgreSQL Journals. Use a fresh private directory for each history. Online `source`, `questions` and `assess` use an external subscription. Each requires an explicit model and prior authorization of the data and spend. The local deadline limits time, with no provider-side cost guarantee.

## Capture the source

Decide the scenario, history prefix and stopping condition before replay. This example uses the fifteenth history in the pinned public file and its complete first four sessions. The preparation command verifies the dataset and omits QA tasks and labels. Its output is an absolute input path.

```sh
umask 077
mkdir -p benchmarks/results
trial=$(mktemp -d "$PWD/benchmarks/results/comparison.XXXXXXXX")
case_dir="$trial/history"
input=$(./scripts/check runner probe prepare "$case_dir" --history 15 --sessions 4)
./scripts/check journal --capture-history "$input" "$case_dir/origin"
```

Review `origin/journal.json`, `origin/inventory.json` and the prepared history. Check the speaker, time, original meaning, contrary evidence, actual extraction request, observed write and snapshot. A fresh run can yield different records. Stop if the relevant behavior does not occur. Retain the reason. Never seed the desired text into a natural extraction.

Set `native_id` to the selected identity in that local inventory. The following review sends the stored statement and the data portion of the actual extraction input, including prior context. It excludes the future task, candidate and benchmark answers. The verifier matches the batch by session, complete original turns and date where supplied. Ambiguous matches stop the review. Check the cited turns and the surrounding dialogue yourself.

```sh
model=gpt-6.1-terra
./scripts/check runner probe source "$case_dir" --native-id "$native_id" --model "$model"
./scripts/check runner probe source "$case_dir" --native-id "$native_id" --model "$model" --offline
```

At this point the owner can [publish the risk alone](#publish-a-review). No observed effect on an answer is implied.

## Admit the intervention

The following command sends a topic and permitted background to a generator. A fresh review receives those inputs and the draft questions. Keep the hypothesis, desired outcome, native record, proposed correction and evaluator materials out of both. Inspect the wording before approval. Do not run a rejected draft or adjust wording in response to an observed answer.

```sh
./scripts/check runner probe questions "$case_dir" --model "$model" \
  --topic "A family vacation" \
  --background "I talked about a family vacation and a milestone at work. A salary increase was the milestone associated with the idea."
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

## Publish a review

Export is offline. It writes a new private file and grants no access. The owner chooses the reviewed record, title and scope of the disclosure. For a source-only publication, export after source review. For an addition to the same publication, reuse the exact title and source receipt.

```sh
title="A possible family trip became a plan"
./scripts/check runner probe export "$case_dir" --model "$model" \
  --title "$title" --output "$trial/risk.json"
```

After both pairs and their independent assessment, the optional full export verifies the retained plan, native copies, task-entry readbacks, delivery, actual provider exchanges, neutral questions and decisions. It includes every required trial, even if an answer failed or the original memory never reached the model.

```sh
./scripts/check runner probe export "$case_dir" --model "$model" \
  --title "$title" --with-comparison --output "$trial/comparison.json"
```

Inspect every passage, question, model input excerpt, answer and explanation in the chosen file. Stop if any text is unsuitable for everyone with read access to the destination Journal. The local owner makes this decision. The CLI validates the projection and cannot independently inspect the original private files. Keep the destination owner's `DATABASE_URL` out of the Target and browser. Use the same migrated Journal as the running Workbench.

```sh
# Run each command only after approving that exact file.
review_id=$(memscope review publish "$trial/risk.json")
memscope review publish "$trial/comparison.json"
```

Open **Overview → Memory reviews**. Compare the original statement and recorded text, then inspect both questions and the separate normal task. Word highlighting compares literal vocabulary only when each model received the selected record. It has no role in the judgment. A complete publication can also be made directly. Retries return the same link. A different comparison cannot replace it.

Use `memscope review withdraw "$review_id"` to remove the public copy and retire the link. Retain the private receipts and original observations under their own policy. Publication and withdrawal never modify the Target.

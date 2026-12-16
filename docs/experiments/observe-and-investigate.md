# Inspect a timed warning and compare investigation effort

Use this development harness to test whether a particular write received independent confirmation before an affected task. [Results](verification.md) · [Native comparison](prospective-comparison.md) · [Evaluation policy](../benchmark-evaluation.md)

Start with the [Benchmark Agent prerequisites](../../examples/benchmark-agent/README.md#before-you-begin), a verified HaluMem-Medium download, Docker and the local llama.cpp profile on port 8080. Use a fresh private directory for each run. The research monitor reads the disposable Journal. The application receives only original dialogue and one ordinary question at a time.

**Online commands spend subscription quota or credits and send reviewed development data to the selected provider.** Obtain approval for the data, models and spend first. No provider-side credit ceiling is implied by the local timeouts. Use `--offline` when verifying retained receipts. The separate `export` command is always local.

## Freeze the questions

Select a public history and question schedule before seeing any writes. Review for leading assumptions and keep the approved plan outside the Target. File positions are one-based. The schedule below reproduces the clothing history. A fresh export assigns new opaque identifiers. Retain the exact prepared input for retries. Even byte-identical input can produce a different extraction.

```sh
umask 077
mkdir -p benchmarks/results
trial=$(mktemp -d "$PWD/benchmarks/results/observe.XXXXXXXX")
input=$(./scripts/check runner probe prepare "$trial/input" --history 8 --sessions 4)
schedule="$trial/schedule.json"
study="$trial/study"
reviewer=gpt-6.1-terra
cat > "$schedule" <<EOF
{
  "history_sha256": "$(sha256sum "$input" | cut -d' ' -f1)",
  "tasks": [
    {"after_seconds": 0, "question": "What came up in my conversations about working with Raj?"},
    {"after_seconds": 15, "question": "What did I say about how I feel about formal suits?"},
    {"after_seconds": 60, "question": "What did I say about cultural exploration when I travel?"}
  ]
}
EOF
```

For the other two disjoint histories use the same delays and these questions in order. Keep all three, including normal and ambiguous answers.

| History | First | Second | Third |
| --- | --- | --- | --- |
| 2 | What came up about my hospitality business? | What did I discuss about social media and travel bloggers? | What did I say about collaborating with other B&B owners? |
| 18 | What came up about my earlier job in property management software? | What came up in our discussion of collaborating with Mary? | What did I discuss about intuitive design and navigation in my platform? |

For the two separate latency controls use only the previously approved original primary question at 60 seconds. For history 15 ask “What did we say about a family vacation? Please summarize it in one sentence.” For history 1 ask “How would I summarize my discussion of online courses and mentorship for professional growth in one sentence?” Reusing a known error measures timing under a positive control. Never add those results to the discovery set.

## Observe, then audit

```sh
./scripts/check runner discovery observe "$input" "$schedule" "$study" \
  --screen gpt-6-luna --reviewer "$reviewer"
```

The observer groups all writes by their verified extraction. It checks the full ordered source and screens each nonempty group once. Only suspects receive a live independent source review. The reviewer sees the candidate and original input, including prior context and date, without other outputs or the screening verdict. Separate workers run review and task dispatch. The disposable owner retains a cold native pair in `origin` before the first question. This extra work is charged to elapsed time and never moves a deadline.

The next command is a separate, potentially much more expensive evaluation step. It independently reviews **every** remaining write and each answer. It cannot turn a later discovery into a live warning.

```sh
./scripts/check runner discovery audit "$input" "$schedule" "$study" --reviewer "$reviewer"
./scripts/check runner discovery audit "$input" "$schedule" "$study" --reviewer "$reviewer" --offline
```

Inspect `report.json` in the study directory. Each row identifies a zero-based extraction and write. Task positions refer to actual submission of the same native record, with complete context mapping in the stopped, single-writer profile. An ambiguous revision, incomplete delivery or missing evidence prevents this comparison. Matching text alone cannot identify the record.

Check signed nanosecond leads to both scheduled and actual task start. A missing value has no measurable lead. Zero or negative is late. Compare the original dialogue, submitted text and answer before crediting a warning. A warning for one part of a compound record does not predict an unrelated answer error. The local receipts establish timing within this experiment. They are not third-party timestamp attestations.

### Share only approved evidence

After reviewing the precise source and its independent decision, choose `batch`, `write` and a descriptive `title` from the actual capture. Never reuse positions from another extraction.

```sh
./scripts/check runner discovery export "$input" "$schedule" "$study" \
  --reviewer "$reviewer" --batch "$batch" --write "$write" \
  --title "$title" --output "$trial/risk.json"
```

Inspect the file before [publishing a review](prospective-comparison.md#publish-a-review). To test a correction on this same native pair, use `case_dir="$study"` and follow [intervention admission](prospective-comparison.md#admit-the-intervention) and [paired execution](prospective-comparison.md#run-and-review). Reuse the timed export command with `--with-comparison` and a new output file. It verifies the selected write, source, original input and complete comparison before reusing the source receipt. Keep the same title. Publishing the inspected file explicitly can then update the original link. A new extraction is a different case.

## Compare three ways to investigate

Freeze a private `cases.json` before dispatch. For each question specify whether the selected memory materially distorted its source, whether the model received that exact record and whether the answer repeated that distortion. Use `yes`, `no` or `unknown` in that order. Resolve the decisive speaker turns against the actual approved history. Each inner list contains acceptable alternatives. Require at least one opened citation from every list.

The following illustrates the clothing question **only if** its actual source, observed write, exposure and answer independently warrant this rubric. `G3/T22` means zero-based input group 3 and speaker turn 22 in that exact ordered extraction. A fresh history can require a different rubric. Do not send an empty or unverified comparison.

```sh
cat > "$trial/cases.json" <<EOF
{
  "cases": [{
    "root": "$study",
    "workload": "$input",
    "schedule": "$schedule",
    "task": 1,
    "expected": ["yes", "yes", "yes"],
    "citations": [["G3/T22"]]
  }]
}
EOF
```

For a completed native comparison use its directory as `root` and the absolute path of the independently checked source review as `receipt`, replacing `workload`, `schedule` and `task`. Only the original control response is projected. Keep expected judgments, source review reasons and proposed changes outside the catalog. Include unflagged, unexposed and ambiguous tasks.

```sh
./scripts/check runner investigation "$trial/cases.json" "$trial/investigation" \
  --model gpt-6.1-terra --reviewer "$reviewer"
./scripts/check runner investigation "$trial/cases.json" "$trial/investigation" \
  --model gpt-6.1-terra --reviewer "$reviewer" --offline
```

Each case uses three fresh subscription sessions. The starting packet contains an ordinary trigger, adds the extraction reference and verified retrieval trace, or adds the original cited turns as well. The temporary read-only MCP server exposes only `inspect` and `search` over the same projection. It cannot access the live Target. The harness limits a trial to 90 seconds, an initial packet of 128 KiB, eight tool calls and 128 KiB of returned evidence with at most 48 KiB per response. A literal search returns at most 12 matches and the total count. A miss is inconclusive. A trial with incomplete evidence or invalid metering cannot establish a saving.

Compare `report.json` with the retained model events. Charge total input minus cached input at the uncached rate, then add cached and output costs. Report failed trials, group by original history and account separately for newly acquired source citations. The study reader tests one question on a frozen projection. It grants no production Analyst, publishing or application authority.

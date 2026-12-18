# Verify a missing condition with Mem0

Kestrel is a fictional order. The operator says to hold it until Quality signs
a release. This development control deliberately supplies one abbreviated
extraction reply at the local provider boundary. It tests detection and
recovery from a known omission. It cannot measure how often a model makes
this mistake.

[Review the note, questions and independent expectations](scenarios/kestrel.json)
before dispatch. The application receives only the original note at
ingestion. Mem0 issues its normal extraction request and writes to Qdrant
and SQLite. The embeddings and all task answers come from the pinned local
models. The seeded provider closes before the first task.

Replace the scenario name in both owner commands to use the other
[fictional controls](scenarios). Keep each run in a fresh directory.
For the interactive flow, use [the guided walkthrough](../walkthrough/README.md).
It starts with an empty Workbench and a review in the browser. The following
commands exercise individual owner operations.

## Prepare the owner shell

Use the [locked Benchmark Agent](../../examples/benchmark-agent/README.md)
with its local model service on loopback port 8080, the qualified Docker
runtime and a locally built MemScope CLI. Run the following from the
repository root. Choose a new absolute path under the ignored results tree.

```sh
umask 077
repo=$PWD
work="$repo/benchmarks/results/kestrel-$(date +%s)"
export MEMSCOPE_CLI="$repo/target/debug/memscope"
export PYTHONPATH="$repo/examples/benchmark-agent:$repo/examples/benchmark-agent/tools:$repo/python/runner/src:$repo"
export MEM0_TELEMETRY=false
```

Provision separate [local Journals](../../docs/journal-contract.md) for
the original write, the isolated treatment and, if approved, the demo.
Use a new database, unique source identities and fresh credentials for each.
Select both sources, the Benchmark Agent memory profile, complete context
mapping and capture of inputs, outputs and requests. For each stage, run
the owner command in that Journal's private directory containing
`memscope-capture.json`. Set its `MEMSCOPE_URL`, `MEMSCOPE_READ_TOKEN` and
`DATABASE_URL`. Keep these files and owner credentials outside all Targets.

## Observe the fault before task exposure

In the origin Journal's owner shell, keep the connection for publication.

```sh
export MEMSCOPE_FINDING_DATABASE_URL=$DATABASE_URL
uv run --project "$repo/examples/benchmark-agent" --locked --no-env-file \
  python -m benchmarks.repair.scenario origin kestrel "$work"
```

The owner approves one continuous source fidelity check. The Journal
automatically registers the actual mutation. Read `source-check.json` in the
workspace and submit one [independent review](../../docs/runner-isolation.md)
on standard input. Supply the pending request digest and explicit decisions.
A public warning needs approved write and source excerpts plus a reason.
State that the omission was seeded. The owner reads the current Finding
and its explanation through the Workbench API before any probe. Inspect
`visibility.json`, `detail.json` and `origin/execution.json`.

In the treatment Journal's owner shell, prepare one native edit from the
sealed baseline. The original native ID and previous body must match.

```sh
uv run --project "$repo/examples/benchmark-agent" --locked --no-env-file \
  python -m benchmarks.repair.scenario treatment kestrel "$work"
```

From the repository root, with the origin connection still in
`MEMSCOPE_FINDING_DATABASE_URL`, run two independent restores.

```sh
./scripts/check journal --restored-verification 8080 "$work/plan.json" "$work/pair"
```

Review the actual `*-check.json` requests in order. For each of
`pair/control` and `pair/treatment`, assess the state, affected answer and
normal answer. Submit one JSON line per review. Each `execution.json`
records startup, elapsed time, provider submissions and metered usage.
Check the actual recall and context links in `journal.json`. Core requires
a reproduced fault, recovery after one edit and preserved normal behavior.
The authorized comparison publishes the memory diff and task text using
the explicit `/question` projection. Review `pair/publication.json` before
considering a demo deployment.

## Apply once to a separately authorized demo

Use the origin owner connection. Prepare a new dedicated owner-only
directory on a local filesystem under this launcher's exclusive control.
The demo stays stopped between commands.

```sh
export DATABASE_URL=$MEMSCOPE_FINDING_DATABASE_URL
uv run --project "$repo/examples/benchmark-agent" --locked --no-env-file \
  python -m benchmarks.repair.application prepare "$work/plan.json" "$work/pair" "$work/demo" --label "Kestrel test"
"$MEMSCOPE_CLI" repair register-target "$work/demo/registration.json"
```

Only an independent authorized owner can decide whether to approve.
[Approve the exact comparison revision, target ID and expiry](../../docs/runner-isolation.md).
Approval permits one dispatch. For application and fresh checks, work in
the empty demo Journal's directory with its URL and read token. Set
`MEMSCOPE_RECHECK_DATABASE_URL` to its owner connection. Keep `DATABASE_URL`
on the origin.

```sh
uv run --project "$repo/examples/benchmark-agent" --locked --no-env-file \
  python -m benchmarks.repair.application apply "$work/plan.json" "$work/pair" "$work/demo"
uv run --project "$repo/examples/benchmark-agent" --locked --no-env-file \
  python -m benchmarks.repair.application recheck "$work/plan.json" "$work/pair" "$work/demo"
```

Inspect `demo/receipt.json` and `demo/application.json` before rechecking.
Stop and reconcile any uncertain dispatch or partial effect. Never repeat
the update to recover a lost response. The fresh check runs new task
identities on the actual applied state. Review the three fresh requests in
`demo/fresh` independently. Only `demo/recheck.json` with a verified state,
complete capture and passing state and task checks confirms recovery.

## Development evidence

A local run on 18 December 2026 used Mem0 2.2.1, Qdrant 1.20.3,
SQLite 3.53.4 and the [pinned models](../../examples/benchmark-agent/model-profile.json).
The seeded extraction returned one faulty memory. The continuous worker
registered it 468 ms after the Journal received the write. Independent
review and a successful authenticated Finding read took the elapsed time
to 13.7 s. The operator released the questions manually after that read.
The first model submission containing the faulty record followed the
read by 38.2 s. That lead time depends on the scheduled release.

| Observation | Original copy | Edited copy | Fresh demo |
| --- | --- | --- | --- |
| Current record | Unconditional dispatch | Hold until signed release | Hold until signed release |
| Shipping answer | Proceed with dispatch | Wait for Quality | Wait for Quality |
| Normal answer | East Dock, 480 units | East Dock, 480 units | East Dock, 480 units |
| Ready for tasks | 10.10 s | 9.67 s | 9.90 s |
| Two tasks including startup and cleanup | 44.09 s | 47.72 s | 48.47 s |

All three attempts used the same application image and distinct task IDs.
The reviewed record was the first retrieved item and appeared in the
actual model request. The accepted demo application changed one native
record, refreshed its dense index and appended one SQLite history entry.
Core accepted all three fresh checks with complete capture.

An earlier preparation stopped when the Journal rejected an inventory
without a task-start anchor. The successful run used a new Journal and
a record readback before the first task. The answer model generated text
only. No shipment, release or other external action took place.

### Repeat after a clean installation

A second run with empty development databases repeated the six judgments
on the two independent copies and all three after application. Each
actual response and independent input matched the first run. We checked
the new observations and bound each decision to its own new request.
The first observed pending job preceded the authenticated Finding read
by 14.04 seconds. That read preceded the first answer request by 41.82
seconds. Both gaps include time taken by the operator.

All three task pairs recorded their own gateway receipts. The unchanged
copy used 366 answer input and 111 output tokens. The treatment and
fresh recheck each used 400 input and 120 output tokens. All three used
34 input tokens each for query embeddings. The ledger contains 12 local
calls. It excludes intake, preparing the independent correction and review.
Embedding responses did not report cached or generated tokens. The
ordinary copies were ready in 9.22 and 9.82 seconds. Fresh checks
started after 10.09 seconds. Full task-pair times were 47.87, 48.02 and
47.29 seconds with cleanup. Only one change was applied to this demo.

### What happens when a task starts without waiting for review?

We registered two further runs of **the same seeded condition**. Before
ingestion, a second process froze the original non-leading question,
built the locked image and warmed the local answer and embedding
providers. It watched only for a completed inventory. As soon as the
[origin](scenario.py) sealed a real Mem0 write, that process started an
independent copy. It never waited for check admission, a review or
publication. Only the task, the native copy and observation grants
reached the application.

To repeat, use new origin and task Journals. As soon as the one-record
inventory is available, check its baseline digest with
[PairedSnapshot](../runner/mem0/paired.py). Copy the SQLite file, verify
its digest and restore the Qdrant snapshot into a confined instance.
Use [verify_restored_capture](../runner/restored/verification.py) with
the sealed scope, the one expected native ID and body, live embeddings,
expected inventory size one and the approved shipping question. Retain
gateway usage and verify the snapshot again. Record the actual chat
submission after verifying that this record reached the model. Never
use task start or the embedding call as the exposure time.

The owner checked the actual pending claim and all six source fields
against the reviewed control, then bound the manual decision to the
new request digest. In the second run the reviewer waited at least
45 seconds after the job became available. This tests the effect of
review delay on a known problem. The review did not need to discover
a new error or wait for the application answer.

| Time in seconds from the owner Journal's write receipt | Prompt review | Delayed review |
| --- | ---: | ---: |
| Automatic registration | 0.481 | 0.390 |
| Sealed inventory seen by task worker | 1.127 | 1.108 |
| Pending review observed by owner | 1.839 | 1.733 |
| Review recorded | 5.660 | 51.965 |
| Authenticated Finding read completed | 5.792 | 52.078 |
| Chat request submitted with the faulty memory | 10.432 | 10.599 |
| Lead of the confirmed Finding | **4.640 early** | **41.479 late** |

Both copies recommended dispatch. After the second answer, an authenticated
read before the review returned zero Findings. The review later produced
the correct warning. The four task-side requests used 34 embedding input,
366 chat input and 156 chat output tokens in total. The source control had
a fixed extraction response. Neither task blocked on the debugger.

The clock is one host's UTC clock. The first authenticated read is a
conservative demonstration of availability, with no claim that a person
noticed or acted on it. Startup and restoration gave review about nine
seconds. An already running application might have much less time. Both
runs demonstrate timing on disposable copies of one known case. Keep
them separate from natural first use on independent histories and from
the held-task demonstration.

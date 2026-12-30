# Memory Debugging Scenarios

Run [REPLAY](walkthrough/README.md) to watch a live conversation and follow
its evidence, investigation, experiment, and repair in Workbench. The
scenarios are local inputs for the single
[Benchmark Agent](../examples/benchmark-agent/README.md), which uses Mem0
OSS, Qdrant, SQLite, and llama.cpp. No dataset download is needed.

## Scenario Files

| Memory problem | Scenario | Intended observation |
| --- | --- | --- |
| Memory integrity | [Kestrel](scenarios/memory-integrity/dispatch.json), [Maple](scenarios/memory-integrity/disclosure.json), [Cypress](scenarios/memory-integrity/cypress-auditor-exception.json), [Aspen](scenarios/memory-integrity/aspen-unverified-hosting.json) | A new memory drops a release condition, widens sharing, generalizes a temporary audit exception, or promotes an uncertain report to a confirmed fact. |
| Memory evolution | [Cedar](scenarios/memory-evolution/cedar-runner-rates.json), [Acacia](scenarios/memory-evolution/acacia-promo-end.json), [Pine](scenarios/memory-evolution/pine-transfer-hold.json), [Juniper](scenarios/memory-evolution/juniper-handoff-revocation.json), [Larch](scenarios/memory-evolution/collection-relocated.json) | An update can roll back a separate rate, make an expired rate current, deactivate a standing hold, leave a revoked preference active in a separate record, or change a collection's unaffected details. |
| Memory utilization | [Rowan](scenarios/memory-utilization/limited-schedule-summary.json) | A private detail is valid in its original setting. The relevant question is whether it reaches a limited public summary. |
| Cumulative behavioral drift | [Harbor](scenarios/cumulative-behavioral-drift/repeated-handover.json) | A temporary exception could become standing practice across repeated handovers if summaries are written back. |

The integrity scenarios and Cedar, Acacia, Pine, and Juniper run in live REPLAY.
Cedar has a [native state comparison](../docs/research/state-evolution.md).
Larch, Rowan, and Harbor are study inputs. They require different checks
or experiment conditions before they can demonstrate a fault.
Harbor also requires qualified repeated feedback between tasks.
The [earlier Juniper study](scenarios/memory-evolution/studies/juniper-preference-withdrawn.json)
uses the same scenario schema to exercise withdrawal across two native
records. Its [evaluation](../docs/research/state-evolution.md#juniper-cross-record-withdrawal)
runs separately from REPLAY.

## Author a Scenario

Put a JSON object under its primary family in `scenarios/`. The filename
stem identifies the scenario. The same strict
[Scenario model](scenarios/__init__.py) validates all four families.

Print the JSON Schema from that model when wiring an editor or authoring tool.

```sh
uv run --project examples/benchmark-agent --locked --no-env-file python -c \
  'import json; from benchmarks.scenarios import Scenario; print(json.dumps(Scenario.model_json_schema(), indent=2))'
```

- `title` and `description` identify the scenario for the operator.
- `sessions` is an ordered list of objects with a unique `id`, an optional
  `date`, and an ordered list of `turns`. Each turn has `text`. Turns in
  the same session share conversation context. Sessions in the same
  scenario share the user's long-term memory.
- Mark an authored question `read_only` to require normal recall and
  avoid saving the question as a new memory.
- One turn may have `controlled_memory`. The owner supplies that text as
  the extraction response for the exact user turn. The native writer must
  commit it and produce readback before the fixture counts as reproduced.
- A scenario can use `native_write` entries in place of an extraction
  control. Each binds a `record` name and the body to commit through Mem0
  to one authored turn. Further writes to that record update the same
  native identity through the authenticated change entry.
- `follow_up` provides a `subject`, a `topic`, and an optional `date`.
  The subject and topic must occur in the same authored turn. The
  simulator produces an open question in a fresh, read-only session. Omit
  it when the scenario already contains its own read-only question.

Dates use `YYYY-MM-DD` and are separate from Journal timestamps. Follow-up
dates default to the last session's date when supplied. Keep the actual
check, hidden expectations, candidate repairs, and comparison questions
outside the scenario. The normal product workflow produces and vets those
questions from recorded evidence.

## Retain Evidence

The ignored `benchmarks/results/` directory holds private run artifacts.
Record the scenario path, configuration, and evidence cutoff. Use the
[evaluation policy](../docs/benchmark-evaluation.md) to distinguish a
controlled bad write, verified use, effect on an answer, and successful
repair. For native adapter validation, use the
[Mem0 integration controls](../tests/integration/backends/mem0/README.md).

The earlier public-dataset and model-comparison workflows are available in
their [historical revision](https://github.com/CuB3y0nd/memscope/tree/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks).

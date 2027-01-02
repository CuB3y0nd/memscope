# Walkthrough recordings

The bundled clips were recorded on December 29–31, 2026, using the Benchmark
Agent, Mem0, Qdrant, and the Workbench workflow. The Integrity and State
Evolution clips used Qwen3.5 with Codex Terra Medium for independent reviews
and investigations. North and Falcon used Qwen3 4B with Kimi Code for the
Memory Usage review. The archive includes each fictional scenario's
conversation and its published checks, comparisons, and repair receipts.

| Scenario | Turns | Findings | Verified applications | Retries |
| -------- | ----: | -------: | --------------------: | ------: |
| Kestrel  |    11 |        2 |                     2 |       1 |
| Maple    |    11 |        1 |                     1 |       1 |
| Cypress  |     4 |        1 |                     0 |       0 |
| Cedar    |     9 |        1 |                     1 |       1 |
| Acacia   |     5 |        1 |                     1 |       2 |
| Pine     |     4 |        1 |                     0 |       0 |
| Juniper  |     5 |        1 |                     1 |       0 |
| North    |     6 |        1 |                     1 |       1 |
| Falcon   |     6 |        1 |                     1 |       1 |

Conversation output matches the application transcript and Journal. Each
comparison and subsequent recheck come from the same run. REPLAY and
Workbench follow the same clock, including when the speed changes. At 1×,
the playback follows the recorded timing. Apply and Retry start their
recorded stages when clicked. The full runner makes those calls when
someone runs `./scripts/demo` instead.

Kestrel records two applications and rechecks. The dispatch question, the
Maple sharing question, and the Cedar rate question each have a recorded
retry from the verified repaired state. Cedar also retains the first
comparison, in which the edited answer misattributed the January rate to
the November ledger.

Acacia's original copy answered EUR 96 for June 7. The edited copy and
post-application recheck both answered EUR 120 for June 7. Both copies
identified pallet storage in the normal task. The two paused questions
each have a recorded retry from the verified repaired state.

Cypress revised an unsupported normal question and tested a fact both
copies retained. Both affected answers denied public access after the
exception. The memory correction passed its isolated comparison. After
application, the reviewers disagreed on whether the identical edited answer
could describe the exception as granted. The fresh answer check is
inconclusive and the original pause remains in place.

Pine's original copy said the transfer hold had been lifted. The normal
task asked for the account type. The original copy answered Pine, the
account name, and the edited copy answered Treasury. Workbench withheld
Apply because the original copy failed the normal task.

All runs enabled reply protection. Juniper's handoff paused while its
required header-layout memory awaited review. The earlier recipient memory
was also recalled. A separate Finding links that record to the notice that
withdrew the old recipient across sessions. The isolated comparison and
post-application recheck move the recipient from Pilot Review to Operations
Review while preserving the `JUN-WEEKLY` subject convention in memory. The
pause remained associated with the header-layout memory, so this approved
repair did not offer a Retry for that turn.

North recalled both correct approval rules but submitted only the routing
rule, producing an answer without the mandatory approval address. Falcon's
native recall returned only the report-format rule, producing `10.0 kilograms`
instead of the required `40.0 kilograms`. Their isolated patches change only
recall or context inclusion; stored memories stay unchanged. Each recorded
retry includes the repaired answer and a separate confirmation exchange.

To update a clip, use `benchmarks.walkthrough.export_preview` with the
scenario key, a completed local run directory, and the destination JSON.
Run the exporter in the Benchmark Agent environment from the repository
root with the same Python path as `scripts/demo`. Review the selected
fixture before publication. The exporter checks the authored scenario and
joins each recorded reply to its Journal outcome. An answer annotation
needs the exact independent review receipt from the same comparison copy.
Inspectors can open the recorded Benchmark Agent requests and responses,
along with complete captured attachments from the fictional scenario.
Private logs, provider dispatches, and credentials stay outside the archive.

For North or Falcon, use `benchmarks.walkthrough.export_usage_preview` with
`scope-recall-combined` or `recall-drone-report`, the completed run directory,
and the destination JSON. This exporter validates the captured model context,
independent Memory Usage review, isolated recall patch, and both repaired
answers before publishing the recording.

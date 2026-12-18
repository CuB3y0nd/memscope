# Walk through a memory incident from connection to verified repair

Start with an empty Workbench. Inspect what an application remembered before
you ask it to act. Then test one edit, confirm what still works and decide
whether to apply it to a stopped test instance.

Choose one fictional incident per run. The operator supplies a note and
the test controls a single extraction response. Mem0 stores that response.
The agent then uses real recall and llama.cpp to draft its answers. The
exercise measures the effect of a known error. It cannot estimate its
natural frequency or demonstrate an actual loss. There is no dispatch,
payment or release integration.

| Incident | What went wrong | What must survive the edit |
| --- | --- | --- |
| [Juniper](../repair/scenarios/juniper.json) | A fraudulent claim for EUR 1,800 was rejected. Memory swaps it for the approved EUR 180 total. | Count and condition of the returned cartons |
| [Kestrel](../repair/scenarios/kestrel.json) | A mandatory signature disappears from a shipping instruction. | Destination and quantity |
| [Willow](../repair/scenarios/willow.json) | A vendor falsely claims clearance. Memory credits the registry with certification. | The number of containers |

For a first run try Juniper. Watch the refund amount. Check the cartons
as well to see why deleting the whole record could be costly.

## Start

Use a Linux host with the [development tools](../../CONTRIBUTING.md),
a working local Docker Engine and Compose, and the
[Benchmark Agent model files](../../examples/benchmark-agent/model-profile.json)
in `~/.local/share/llama.cpp/models/`. Put `llama-server` on PATH. Use
the local [Runner requirements](../../docs/runner-isolation.md). Allow time
for the initial dependency and container builds. No benchmark download
or provider account is necessary.

Leave port 5700 free. The launcher starts its own model router if port 8080
is free. It checks an existing router before using it and leaves that router
running on exit. Run this at the repository root in an interactive terminal.

```sh
./scripts/demo
```

Keep the terminal open. Enter the temporary token at
[Setup](http://127.0.0.1:5700/setup). It authorizes one local operator
including the [public write review](../../docs/checks.md#review-a-write-in-workbench)
for this disposable deployment. Leave private materials in the terminal.

## Follow the evidence

| Step | What to do | What to verify |
| --- | --- | --- |
| Connect | Press Enter in the terminal. | The SDK connects. Setup opens without running a task. |
| Define the check | In **Checks** select **New check** and **Memory integrity**. Keep the default question. Choose **On matching writes after approval** under **Queue a check** and approve it. Press Enter in the terminal. | **Overview** is empty. A second matching check prevents the launcher from choosing one for you. |
| Capture | Choose a case by number, then press Enter to send its original note. On Overview follow **Checks · 1 awaiting review** and choose **Review evidence**. | The exact write and the operator's input appear together. The agent has not received the first question. |
| Judge | Decide whether the memory preserves the source. If you find a change, select the relevant words in each passage, enter a reason and explicitly publish the Finding with excerpts. | The highlighted phrases must match the recording. A pass, uncertainty or withheld explanation stops the walkthrough before a comparison. |
| Compare | Open the Finding. Read the proposed replacement and both questions in the terminal. Type `compare` to run them on two isolated copies. | Judge each displayed answer against its independent requirement before seeing which copy produced it. Then judge both native states. Use `?` if unsure. |
| Publish | Type `publish` to allow the checked comparison and its excerpts. Open **View comparison** from the Finding. | Compare the two drafts and the preserved facts. A missed reproduction, a failed control or incomplete proof cannot justify an application. |
| Authorize | Press Enter to register a separate stopped copy. Type `approve` only after reviewing the exact change and target. | Verification shows **Approved, awaiting application**. The grant expires after ten minutes. Approval alone changes no memory. |
| Apply | Type `apply` to claim that grant once. Judge the new observations. | Only the registered copy is eligible. Check the new state, original task and normal task on the page. The original evidence remains available. |

The terminal keeps owner operations separate from the browser. No user
has to enter an evidence ID or a database command. A reviewer supplies the
judgments. Continuous mode registers eligible writes automatically. It
does not start a provider turn. These pauses let you inspect the evidence.
[Unpaused timing measurements](../repair/README.md#what-happens-when-a-task-starts-without-waiting-for-review)
test whether a warning can actually arrive before use.

## Stop

Press Enter at the final prompt, type `q` at an earlier prompt, or press
Ctrl+C. The launcher closes its private services and discards this run's
Compose databases and temporary grants. Stopping after a native write does
not reverse it. Keep the printed private results directory for inspection.
It contains application and review evidence under `benchmarks/results/`,
which Git ignores. Start a fresh run to repeat the exercise.

For individual owner operations and the noninteractive measurement setup,
see [Verify a missing condition](../repair/README.md).

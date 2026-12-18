# Verify offline Runner isolation

Run this check to verify that a local Docker Engine can enforce the Runner's offline execution restrictions and remove a container after completion or a deadline. Use a Linux host with cgroup v2, default Docker seccomp, and the repository's pinned Python and uv tooling.

1. Run the preflight from the repository root.

   ```sh
   ./scripts/check runner
   ```

2. Confirm that it prints `Offline Runner verified completion, deadline, and container cleanup.`

The command builds a fixed control image from a pinned Python base and runs its entry in disposable containers. Before the control writes to its workspace, it checks effective non-root identity, read-only root, absence of external network interfaces and routes, excluded host data and credentials, no added capabilities, no privilege escalation, and active seccomp filtering. It reads the cgroup limits for one CPU, 128 MiB of memory without swap, and 32 processes, then checks the 16 MiB temporary workspace. The overdue control starts a child process and reaches the three-second deadline. The host removes each container by its attempt ownership label and verifies its absence before reporting an outcome.

## Qualify the ordinary application entry

The Runner's release qualification starts the approved Benchmark Agent through its JSON Lines entry once per writable arm. Keep the application and launch and call contracts in the approved artifact. Verify the restored native services, boundary before the first actual task, request correlation and result, independent post-task slots, ending source evidence, and teardown. An unknown or reused request correlation leaves the affected slot inconclusive. Treat process failure, timeout, and invalid response framing distinctly from an observed task result.

The gateway component checks one bounded, tool-free llama.cpp call through a private Unix socket. It verifies effective denial, reservation, and cleanup for that isolated control. The complete same-application smoke also requires actual restored memory, scoped embedding and generation, and Journal evidence. [Runner architecture](architecture.md#validate-and-apply-a-repair)

Run the restored application qualification on a Linux Docker host.

```sh
./scripts/check runner --restored-target
```

The control seals stopped native Qdrant and SQLite state once. The pinned Benchmark Agent starts through its ordinary `run.py` entry in each of two independent copies. It receives one JSON Lines task in the first copy and two ordered tasks with different questions in the second. The application can reach only its own restored Qdrant and a controlled provider over loopback. Before startup the launch checks that a host-only file and the Docker socket are inaccessible. It also verifies guest identity, read-only root, network interfaces, and effective privileges. The provider returns fixed embeddings and reports the memory text it actually received. Each task must have one embedding call, one answer call, and one complete response with the expected request identity and the question actually sent to the provider. The native control then verifies different writes on both copies and an unchanged origin.

This control qualifies the ordinary entry, native recall, response association, and cleanup in a disposable environment. It uses controlled generation and avoids requiring a Journal.

Exercise the same task on two restores from one sealed native baseline. This check uses the real pinned answer profile on a local, offline llama.cpp instance and a separate disposable Journal for each attempt. Install the answer model from the Benchmark Agent profile before running it.

```sh
./scripts/check runner --restored-gateway 8080
```

Use fixed embeddings to isolate restoration and compare the application inputs. The ordinary application makes one metered generation request per attempt through a private Unix socket. The SDK sends bounded writes through a separate private socket with its attempt's Backend Adapter and Execution Hook grants. The Journals reject the peer attempt's read and ingest credentials. Each attempt must record its own request identity, Run and producers, the same original native recall, the same model request and its actual terminal reply. Model answers may vary. Later native writes must stay local to each copy. With the original Qdrant and SQLite stores still closed, the check recomputes their complete file manifest and verifies it matches the sealed baseline. Each attempt's Journal source streams still have unknown ending coverage.

The remaining release checks include an approved application and artifact binding, real embedding access through a restricted gateway, authenticated execution and source identity, verified ending evidence, and recovery after Worker failure.

### Qualify exact recall inside a protected native copy

```sh
./scripts/check runner --protected-recall
```

The Runner opens one cold-restored Qdrant 1.20.3 copy with one shard and
one replica. Its loopback listener shares the Target container's isolated
network namespace. The Runner keeps the signing key in the service
configuration and issues the test token just before guest launch. The Target
receives only an expiring collection-scoped read-write token on a read-only
mount. Using its actual client, the guest verified HTTP 403 for
`delete_collection` and `create_collection` on that collection. An anonymous
`get_collection` returned HTTP 401. [Qdrant access control](https://qdrant.tech/documentation/security/#table-of-access)

The Runner creates a new lifetime for this instance, registers it in a fresh PostgreSQL Journal and gives the guest the SDK bootstrap grant through the existing private relay. The guest writes and searches with the real Mem0 and Qdrant clients and fixed embeddings. The SDK captures the completed upsert and the original scored result. Core resolves the first search to the observed write and follows the exact submitted fragment back to that slot. The control uses a local fixed Chat Completions response to isolate capture from answer generation.

A separate metadata-only change advances the native revision while leaving the point ID, text and native timestamps intact. The next search retains its slot and model input with no write-version link. The first version's reverse-use query still returns only the first invocation. Each search makes one native query and zero additional point, scroll or collection reads. The sealed baseline and stopped source retain their manifests.

This qualifies the protected guest boundary. The ordinary Benchmark Agent preview lacks that lifetime guarantee. Attaching this policy to the full application launch needs its own positive, recreation and restart controls before enabling the capability there. [Native collision control](../tests/integration/backends/mem0/README.md#qualify-retrieval-identity-across-a-native-lifetime-change) · [Journal admission](journal-contract.md#verify-which-version-a-search-returned)

### Verify cleanup after a model deadline

Check an execution deadline while the model request is in flight.

```sh
./scripts/check runner --model-deadline
```

The offline container sends the admitted model request format. A loopback HTTP fixture receives the request and holds the connection open without responding. At its three-second execution deadline, the Runner closes both sides of the gateway before waiting for container removal. The HTTP fixture observes the connection close. The gateway records the attempt once and removes its socket. If headers arrived, the record preserves the HTTP status. Token counts require a complete response. With the pinned Python base already available locally, the check needs no external downloads or running llama.cpp service. A disconnected provider can still be processing a request. Formal acceptance still requires a restored native baseline, attempt-scoped Journal evidence, and the approved application entry.

## Qualify the Sandbox

Use a separate execution boundary for model-generated Bash. The model can use scripts, pipelines, installed programs, and temporary files when they help with the task. A trusted executor runs the command in a disposable environment and the application records the actual invocation. An experiment's container runs approved Target code and qualifies separately. [Inspect AI sandbox design](https://inspect.aisi.org.uk/sandboxing.html)

Before enabling Bash, verify the exact runtime, filesystem and network boundaries with a harmless command. The command can access the declared runtime and bounded scratch space. Host and Target files, native memory, Benchmark inputs and labels, credentials, networking and host control interfaces must be unreachable. Exercise output, time, CPU, memory, process, space and concurrency limits, then verify teardown after success, failure and cancellation. Freeze the runtime, declared tool, call limit and deadline with the workload. Run the tool-free application when that qualification is unavailable.

The optional Benchmark Agent uses direct rootless gVisor. Each call gets a fresh Linux cgroup v2 with one CPU of quota, 1 GiB of memory, no swap, and a 64-task limit. The Worker checks the real limits and runtime placement before releasing the command. A separate supervisor enforces the deadline and cleans up the entire cgroup even if the Worker exits abruptly. The guest receives a read-only approved root filesystem, fresh 4 MiB scratch, an unprivileged identity, a per-user process limit, and loopback only. Commands and combined output each have an 8 KiB cap. The execution deadline is at most 30 seconds, followed by bounded teardown. Successful output is NUL-free UTF-8. A nonzero Bash exit is an observed result. Incomplete cleanup disables further calls from that Worker. [gVisor rootless runtime](https://gvisor.dev/docs/user_guide/rootless/) · [Linux cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html)

Bash can read the runtime's physical clock. For a time-sensitive task, verify that the actual command used the approved business reference date. If the time basis cannot be established, leave the time-dependent result inconclusive. [Time and tool conditions](benchmark-evaluation.md#record-time-and-tool-conditions)

Use a checksum-verified absolute `RUNSC` path with its official companion files and an absolute `ROOTFS` built from an approved image. The preflight uses a root filesystem with Bash and Python. [Install gVisor](https://gvisor.dev/docs/user_guide/install/)

Set `CGROUP_ROOT` to the dedicated absolute cgroup v2 directory assigned by the deployment. The deployment enables `cpu`, `memory`, and `pids` for its children and gives the non-root Worker permission to create, populate, and remove child groups. Launch the Worker from a cgroup that can move its own descendants into those children. The host can delegate through its service manager or provision the subtree directly. The Sandbox uses the kernel's cgroup files for execution and cleanup. [cgroup v2 delegation](https://docs.kernel.org/admin-guide/cgroup-v2.html#delegation)

For deployment, put the Worker, its cleanup supervisor, and the per-call cgroups within one externally managed subtree. When stopping the entire deployment, stop that subtree so the same shutdown reaches any active Sandbox. The preflight checks cleanup after killing the Worker process itself.

Export the pinned image's filesystem from a fresh container. The host owns the resulting directory and the Sandbox mounts it read-only.

```sh
ROOTFS=$(mktemp -d)
(
  set -euo pipefail
  image=python:3.14.10-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604
  fixture=$(docker create "$image")
  trap 'docker rm "$fixture" >/dev/null' EXIT
  docker export "$fixture" | tar --no-same-owner --no-same-permissions -xf - -C "$ROOTFS"
  chmod -R a+rX "$ROOTFS"
)
```

```sh
./scripts/check runner --sandbox "$RUNSC" "$ROOTFS" "$CGROUP_ROOT"
```

Use an owner-only directory and start the trusted listener after the preflight. Associate it with one approved workload. Stop the listener when the workload ends.

```sh
SANDBOX_DIR=$(mktemp -d)
PYTHONPATH="$PWD/python/runner/src" uv run --no-project --no-env-file \
  python -m memscope_runner.sandbox.serve \
  --runsc "$RUNSC" --rootfs "$ROOTFS" --cgroup-root "$CGROUP_ROOT" \
  --socket "$SANDBOX_DIR/bash.sock"
```

The normal benchmark launcher can mount this specific capability read-only and pass it to the ordinary JSON Lines application entry. Compose continues to start the local native services. Use this optional launch path for development runs. Formal comparisons and release Runner admission require freezing the actual runtime and root filesystem with each approved baseline, distinct authority per attempt, and a complete test restoring that baseline. [Run the Benchmark Agent](../examples/benchmark-agent/README.md#offer-bash-to-the-model)

## Verify state and normal behavior in one run

Use two previously reviewed, sealed task-entry checkpoints from the
[native state comparison](../tests/integration/backends/mem0/README.md#compare-one-native-content-replacement).
The private plan keeps the published question, upstream source locator,
independent answer, and approved state reference outside the Target. Set
`behavior_goal` to `preservation` for a normal task at the same published
history cutoff. Set `question`, `reference` (task requirement followed by the publisher answer),
`source_task`, `admitted_input`, `provenance_sha256` for its companion
source mapping, `dataset_file`, `dataset_sha256`, and `state_reference_file`.
Set `workload_sha256` and
`records` to the approved native history digest and complete inventory count.
For each arm in `checkpoints`, provide the absolute `directory`, its manifest
`sha256`, plus the SHA-256 of the original `state-check.json` and `review.json`
as `state_check_sha256` and `review_sha256`. Keep those two files beside each
checkpoint directory.

```sh
./scripts/check journal --restored-verification 8080 PLAN OUTPUT
```

Use an absolute plan path and a new absolute output directory. The local owner
admits both previously verified states and the original question and cutoff.
Before dispatch, the owner approves the required checks and freezes all
independent reference text in the local plan. The owner binds each frozen
reference through Core once its actual Journal subject is available. Each arm restores separate native state and
uses its own Journal. The Benchmark Agent signals readiness from its normal
entry point. Its owning launcher holds the task input, reads the bounded
complete inventory, and sends it to the host owner. The owner retains and
checks that exact inventory against the admitted checkpoint before releasing
the normal JSON Lines task. The artifact stays outside the guest's writable
mounts. The local model
capability permits one exact-question embedding and one pinned tool-free
answer. Content-free local provider loads precede each attempt.

Read each arm's private `state-check.json`, `behavior-check.json`, and
`journal.json` before supplying independent decisions. Send four JSON lines
on stdin in this order: control state, control behavior, treatment state,
treatment behavior. Each line uses that check's exact `request_sha256` and
`decisions` as documented in the
[snapshot procedure](../tests/integration/backends/mem0/README.md).
The owner persists and reads back each decision. `verification.json` records
the plan digest, expected and actual outcomes, and all four check references.
A missing or undecidable slot leaves this screen inconclusive. Each arm also
requires reconciled capture endings from its Backend Adapter and Execution
Hook. A decisive mismatch fails the screen. The command returns a nonzero
status for an inconclusive or failed screen. A passing development screen establishes that the control
reproduced the state violation, treatment met the state check, and both arms
met the normal task requirement. Formal Worker authority, broader coverage,
regression and authorization to apply a Patch remain separate gates.

### Compare the original task

Set `behavior_goal` to `recovery` and use the exact publisher question from
the approved workload. The launcher verifies the source task identity,
wording, reference answer, and history cutoff against the approved input,
source mapping, and publisher dataset before either arm starts.
A recovery plan also freezes a `regression` object. Supply its `question`,
`source_task`, and `reference` from a separate original normal task at the
same approved cutoff. The launcher verifies both task identities against the
pinned source and reserves both complete inputs before dispatch. Each restored
copy executes the original task, then the normal task, through the same
application process. The model gateway grants a separate embedding and
answer reservation for each exact question.

Review control state, control behavior, control regression, treatment state,
treatment behavior, and treatment regression in that order. Each review uses
its own actual subject and approved independent reference. Core verifies
that the normal result follows the original result in the same restored arm
and reconciles both sources across both Runs. A recovery pass requires the
original control failure, treatment success, and satisfaction of the normal
task in both arms. The same state and capture requirements apply to both goals.

With the expected state checks and both endings verified, two satisfactory
answers yield `control_not_reproduced`.
If the treatment violates the check, Core retains `not_met` and the actual
check results. An unresolved check or missing capture leaves the comparison
`inconclusive`. The command exits successfully only for `passed`.

Read the native recall and actual submitted context in each arm's private
`journal.json` before attributing any answer difference to the memory edit.
A single paired comparison measures the observed behavior for that setup.
Retain the normal-task result in the same admission and run approved
repetitions for a formal recovery claim.

## Check cold native storage

On a Linux Docker host, run the native cold-copy control from the repository root.

```sh
./scripts/check runner --cold-copy
```

The command uses the pinned Mem0 and Qdrant builds with a controlled embedding client. It writes an exact native memory and scoped SQLite history, closes Mem0, stops Qdrant, and seals the complete staged tree. It then restores two independent copies, checks their native identity, recall and SQLite history, writes different values, and restarts each copy to verify isolation and persistence. The command reports the actual clone modes for the checkout filesystem and system temporary directory. It rechecks the baseline and cleans the disposable containers and files when the control finishes.

The measured Linux control restored the same native record on a Btrfs reflink and a cross-filesystem byte copy. The native stage had about 843 MB of logical data. The artifact had the same manifest after both attempts. This verifies the filesystem and native restore capability with controlled embeddings. Experiment admission, real model and tool access through the same isolated attempt, and the signed observation boundary remain tracked in [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6). See the [Linux reflink contract](https://man7.org/linux/man-pages/man2/FICLONE.2const.html).

## Register a prepared Runner artifact

Use the private Runner store to register a prepared `SealedBaseline`. The
registration pins its full native filesystem manifest, the ordinary Docker
image and its actual default launch, a sealed startup configuration, and
the correlated JSON Lines task contract. Registration leaves native state
unchanged and only inspects the image. Keep the files in the same protected
store for the lifetime of the reference.

The startup descriptor holds approved configuration without credentials.
The task contract is a sealed JSON file containing `kind` with value
`json_lines`, `request_id_field` with value `request_id`, and the actual
positive `max_frame_bytes`. Both files and the baseline belong inside the
same absolute store. Prepare them as readonly regular files.

```sh
export PYTHONPATH="$PWD/python/runner/src"
uv run --no-project --no-env-file python -m memscope_runner.artifacts \
  --store "$STORE" --byte-limit "$NATIVE_BYTE_LIMIT" register \
  --baseline "$BASELINE" --baseline-sha256 "$BASELINE_SHA256" \
  --image-id "$IMAGE_ID" --startup "$STARTUP" --task-contract "$TASK_CONTRACT"
uv run --no-project --no-env-file python -m memscope_runner.artifacts \
  --store "$STORE" --byte-limit "$NATIVE_BYTE_LIMIT" inspect "$ARTIFACT"
```

The image ID is the exact local `sha256:` identity. Inspect reopens the
registered identity and repeats the data and launch checks. Missing files,
changed bytes, symlink paths, or another installed image fail verification.
Use `./scripts/check runner --restored-target` to register the real
Benchmark Agent and run it on independently cloned Mem0 state. Product
admission still requires its own scope, permissions, execution budget,
and dedicated Worker.

## Read a retained development experiment

The paired verification command admits the plan in Core before dispatch. It
reserves the two exact task frames and records the admitted check and
independent input revisions, native artifacts, two Journal identities, and their
before-dispatch positions. It binds each arm only after verifying both stored
checks, including the state anchor tied to the exact start and the terminal
result from the same run. Core keeps the original plan and bindings immutable.
Missing or undecidable arms remain inconclusive.

The restored application closes its SDK collectors at shutdown. A private
supervisor frame carries the two source reports separately from the
ordinary task responses. The Runner retains claims before removing the
isolated container. Core
checks the exact producer, epoch, numbered observations, known gaps, and
declared attachments at the binding cut. Read each source's `gaps` in the
arm's `capture` record, and read `report_issues` for failures of the
report as a whole. An empty source list of gaps means its finite delivery
was reconciled under this local attempt. A missing report, unsettled
producer, unexpected stream, missing sequence, or incomplete attachment
leaves verification inconclusive. The original check decisions remain
visible for investigation. Formal Worker authorization and broader
observation coverage still have separate qualification.

Use the control Journal's owner connection to read the retained plan and
outcomes in another process while that Journal exists.

```sh
memscope experiment read EXPERIMENT_ID
```

The Runner supplies the control Journal DSN as `DATABASE_URL` and the
treatment Journal owner DSN as `MEMSCOPE_TREATMENT_DATABASE_URL` for admission
and binding. They stay outside the plan and Target. The local owner prepares
each private check's input with `memscope check freeze-reference` before admission.
The retained aggregate evaluates every required slot, including the normal task when planned. The development
Runner verifies the sealed baseline and the actual native readback.

For a disposable qualification, read the exported `verification.json` and
the per-arm review files in the private output directory after teardown.
The CLI reads the database record when the owner keeps the control Journal.
The original arm Journals hold the full check bodies. Formal experiment
admission and authorization to apply a patch remain separate steps.

## Read a comparison from a Finding

An administrator can admit a new comparison for an exact applicable public
Finding. Use distinct Journals for the original Finding, control and treatment.
Each arm uses public checks and independently approved external excerpts. Use
`memscope check freeze-comparison-reference FILE` in each arm to approve its
ordered reference before execution. The Finding's check and independent facts
must match the comparison slot for its subject type. The origin also needs a
qualified snapshot in the same native scope and its actual task entry. Core
checks that entry at the Finding's immutable evidence cut against the full
approved task, apart from the attempt's newly reserved request ID.

Use the local owner connections in `DATABASE_URL` for control,
`MEMSCOPE_TREATMENT_DATABASE_URL` for treatment, and
`MEMSCOPE_FINDING_DATABASE_URL` for the origin.

```sh
memscope experiment admit-for-finding FINDING_ID FINDING_REVISION PLAN
memscope experiment bind EXPERIMENT_ID CONTROL_CHECKS
memscope experiment bind EXPERIMENT_ID TREATMENT_CHECKS
memscope experiment publish EXPERIMENT_ID
```

Publish reads each retained arm from its original Journal, verifies its
approved checks and scopes, and seals the result under the original Finding
revision. An exact retry returns the same publication. A partial comparison
retains its missing arm and inconclusive decision. Publish after both arms
have finished if the comparison should include both. Run a fresh comparison
for additional results. Held evaluation stays in its owner-only workflow.

Open the Finding and choose **Verification** to inspect the required and
independent outcomes, fixed check positions, and capture gaps. Check
identifiers belong to their arm Journals. The Workbench displays the approved
summary through the origin session. Read access to an origin Finding carries
no access to the arm Journals. Use
`memscope experiment withdraw EXPERIMENT_ID EXPERIMENT_REVISION` to remove
the published summary from the Workbench while retaining its stored result.
Comparison publication conveys no approval for native application.

### Verify a recovery from a reviewed write

A public write Finding can also own a recovery comparison. Before any
probe task, use the original native artifact to import an owner-verified
record readback for the exact write. Include the original `manifest.json`
as a verified snapshot artifact. The independent Finding check must see
both the write and its readback at its fixed Journal position. Its
public explanation can be seen in the Workbench before launching the
approved probe. Observe that visible warning before dispatch when testing
early detection. The later model request must actually include the
reviewed memory.

Use `--restored-verification` with an owner-approved recovery plan.
The local plan names `origin_finding` with its exact `id`, `revision`,
and public excerpt `reference_source`. Supply the origin owner connection
as `MEMSCOPE_FINDING_DATABASE_URL`. Keep the same control and treatment
checkpoint fields, and provide the frozen `comparison_file`, verified
`replacement_receipt` and `replacement_journal`, plus the
`replacement_source` in that Journal. The comparison file retains the
original ingestion workload, approved replacement, inventory and
independently reviewed neutral questions. Use the original history
without altering it, and keep the separate normal task and its
independent expectation in `regression`.

Core checks that the control uses the original native baseline. Before
publication, it verifies the exact write against both complete
inventories and requires one changed body with the same native ID. Both
model requests must use that record at the same recall position and
match outside its injected text. Control must reproduce the problem,
treatment must recover, and the normal task must satisfy its own check
in both copies. The Workbench shows the approved result on the
Finding's Verification tab. The scoped native Runner also checks the
full point readback and its single write receipt. Unsuccessful or
unresolved runs retain their local evidence for diagnosis.

To publish the exact memory diff and actual task answers, review those texts
and explicitly select the public task field on the owner command.

```sh
memscope experiment publish EXPERIMENT_ID --recovery-task-text /question
```

The JSON pointer selects one string from each captured task input. The local
verification plan accepts the same explicit pointer as
`origin_finding.recovery_task_text`. The original and replacement memory text,
the affected question and answers, and the normal question and answers become
part of the retained origin publication. The same inputs must be present in
both copies. Missing or oversized text blocks this opt-in publication without
truncating any evidence. Omit the option for a decision-only publication.
An exact retry keeps the original disclosure. Withdraw a previous result and
run a new comparison to publish at a different disclosure level.

For the [family vacation development case](benchmark-evaluation.md#verify-source-fidelity-on-the-mainline),
freeze the two neutral vacation questions and the distinct raise question
before execution. Evaluate each primary wording in a fresh pair of copies.
This qualifies a review that was visible before a scheduled use. Automatic
semantic dispatch and applying a repair each require separate evidence.

### Approve a verified change for a stopped demo

Review the exact memory diff, the two actual answers and the normal-task
checks in Verification. Use the original owner Journal as `DATABASE_URL`.
`RepairTarget` identifies the instance. `RepairState` reports approval,
application and recheck status. The MVP limits eligibility to an isolated,
stopped demonstration instance. The owner and native executor enforce that
restriction independently of the example workload. A display label never
confers permission to write.

Register an independently prepared, stopped demo restored from the verified
control baseline. The registration JSON takes `target_id` for the dedicated
deployment, its display `label`, and the admitted `baseline_sha256` and
`native_scope`. The registration contains no credentials or endpoint.

```sh
memscope repair register-target TARGET_REGISTRATION.json
memscope repair approve COMPARISON_ID COMPARISON_REVISION TARGET_ID --expires-at UNIX_SECONDS
```

Core requires the exact published verified change and a current Finding.
The demo must match the candidate's baseline and native scope. An exact
retry returns the retained approval. A different demo or expiry requires a
fresh comparison. Verification displays the approved demo and expiry through
the existing read permission. The approval records intent. Native execution
must separately prove current authorization, quiescence, and the exact
live preconditions, then retain the application and fresh recheck.

### Verify application and fresh behavior

The [owner runbook](../benchmarks/repair/README.md) walks through the
one-record control. Keep the application Journal separate from the origin,
control and treatment. Set its owner connection in
`MEMSCOPE_RECHECK_DATABASE_URL`. The Workbench session does not grant
native write access.

1. The stopped demo executor calls `memscope repair claim` for the comparison,
   revision and target. The owner records a single-use claim. A lost receipt
   requires reconciliation. Repeated calls cannot mint a new permit.
2. Check the quiescent instance, scope, native precondition and expiry
   before writing. Stop on drift. Record the observed outcome with
   `memscope repair record`. A native write alone leaves verification open.
3. Run the affected and normal tasks with fresh identifiers. Use
   `memscope repair prepare-recheck` and `memscope repair recheck` to bind
   the new inventory, actual tasks, independent inputs, judgments and
   capture completion to that application. A different plan, incomplete
   evidence, stale task or failed normal control cannot verify the repair.
4. In Overview open the Finding, then **View comparison**. Check the native
   diff and the two pairs of answers. The demo panel reports approval,
   execution and the fresh checks separately.

A source check keeps its own historical cutoff. The owner may seal the
cold baseline afterward. Admission pins an exact later owner readback of
the same record and text against that manifest and rejects an intervening
observed mutation of the record through the snapshot cut. Publication
revalidates the pinned witness. Later readback cannot supply a missing fact
to the original source check.

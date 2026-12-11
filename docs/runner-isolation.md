# Verify offline Runner isolation

Run this check to verify that a local Docker Engine can enforce the Runner's offline execution restrictions and remove a container after completion or a deadline. Use a Linux host with cgroup v2, default Docker seccomp, and the repository's pinned Python and uv tooling.

1. Run the preflight from the repository root.

   ```sh
   ./scripts/check runner
   ```

2. Confirm that it prints `Offline Runner verified completion, deadline, and container cleanup.`

The command builds a fixed control image from a pinned Python base and runs its entry in disposable containers. Before the control writes to its workspace, it checks effective non-root identity, read-only root, absence of external network interfaces and routes, excluded host data and credentials, no added capabilities, no privilege escalation, and active seccomp filtering. It reads the cgroup limits for one CPU, 128 MiB of memory without swap, and 32 processes, then checks the 16 MiB temporary workspace. The overdue control starts a child process and reaches the three-second deadline. The host removes each container by its attempt ownership label and verifies its absence before reporting an outcome.

## Check the direct-answer model gateway

Use a dedicated loopback Ollama instance with cloud access disabled and the [pinned answer model](../examples/reference-agent/model-profile.json) installed. Use the same Docker and cgroup configuration as the offline check.

1. Start the dedicated provider on an available loopback port. This example uses `21606`.

   ```sh
   OLLAMA_HOST=127.0.0.1:21606 OLLAMA_NO_CLOUD=1 ollama serve
   ```

2. Run the model check from the repository root.

   ```sh
   ./scripts/check runner --model 21606
   ```

3. Confirm the JSON report contains the fixture answer `Asteron-742`, one provider call with status `200` and both token counts, two admission denials with status `403`, and an exhausted-budget response with status `429`. Confirm both cleanup fields report `verified`.

The check builds the locked Reference Target, verifies the installed model digest, and runs its original direct-answer function with fixed context. The container has no external interface. Its only model route is a read-only bind mount of a private Unix socket. The gateway admits the fixed non-streaming, tool-free request, reserves its single call before forwarding, and records a request ID, provider status, wall time, and token counts when available. The container checks direct IP egress before importing the answer function. The host verifies container removal and closes the gateway before reporting the outcome.

The Target has a 50-second deadline and the gateway uses a 40-second provider socket inactivity timeout. Provider completion after disconnect, total provider wall time, native baseline admission, Mem0 embedding, isolated Journal evidence, and Worker recovery require separate qualification. [Runner architecture](architecture.md#validate-and-apply-a-repair)

## Check cold native storage

On a Linux Docker host, run the native cold-copy control from the repository root.

```sh
./scripts/check runner --cold-copy
```

The command uses the pinned Mem0 and Qdrant builds with a controlled embedding client. It writes an exact native memory and scoped SQLite history, closes Mem0, stops Qdrant, and seals the complete staged tree. It then restores two independent copies, checks their native identity, recall and SQLite history, writes different values, and restarts each copy to verify isolation and persistence. The command reports the actual clone modes for the checkout filesystem and system temporary directory. It rechecks the baseline and cleans the disposable containers and files when the control finishes.

The measured Linux control restored the same native record on a Btrfs reflink and a cross-filesystem byte copy. The native stage had about 843 MB of logical data. The artifact had the same manifest after both attempts. This verifies the filesystem and native restore capability with controlled embeddings. Experiment admission, real model and tool access through the same isolated attempt, and the signed observation boundary remain tracked in [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6). See the [Linux reflink contract](https://man7.org/linux/man-pages/man2/FICLONE.2const.html).

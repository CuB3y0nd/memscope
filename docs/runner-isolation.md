# Verify offline Runner isolation

Run this check to verify that a local Docker Engine can enforce the Runner's offline execution restrictions and remove a container after completion or a deadline. Use a Linux host with cgroup v2, default Docker seccomp, and the repository's pinned Python and uv tooling.

1. Run the preflight from the repository root.

   ```sh
   ./scripts/check runner
   ```

2. Confirm that it prints `Offline Runner verified completion, deadline, and container cleanup.`

The command builds a fixed control image from a pinned Python base and runs its entry in disposable containers. Before the control writes to its workspace, it checks effective non-root identity, read-only root, absence of external network interfaces and routes, excluded host data and credentials, no added capabilities, no privilege escalation, and active seccomp filtering. It reads the cgroup limits for one CPU, 128 MiB of memory without swap, and 32 processes, then checks the 16 MiB temporary workspace. The overdue control starts a child process and reaches the three-second deadline. The host removes each container by its attempt ownership label and verifies its absence before reporting an outcome.

## Qualify the ordinary application entry

The Runner's release qualification starts the approved Reference Target through its JSON Lines entry once per writable arm. Keep the application and launch and call contracts in the approved artifact. Verify the restored native services, boundary before the first actual task, request correlation and result, independent post-task slots, ending source evidence, and teardown. An unknown or reused request correlation leaves the affected slot inconclusive. Treat process failure, timeout, and invalid response framing distinctly from an observed task result.

The earlier gateway component evidence qualified one bounded, tool-free Ollama call through a private Unix socket. It verified effective denial, reservation, and cleanup for that isolated control. The complete same-application smoke also requires actual restored memory, scoped embedding and generation, and Journal evidence. [Runner architecture](architecture.md#validate-and-apply-a-repair)

## Check cold native storage

On a Linux Docker host, run the native cold-copy control from the repository root.

```sh
./scripts/check runner --cold-copy
```

The command uses the pinned Mem0 and Qdrant builds with a controlled embedding client. It writes an exact native memory and scoped SQLite history, closes Mem0, stops Qdrant, and seals the complete staged tree. It then restores two independent copies, checks their native identity, recall and SQLite history, writes different values, and restarts each copy to verify isolation and persistence. The command reports the actual clone modes for the checkout filesystem and system temporary directory. It rechecks the baseline and cleans the disposable containers and files when the control finishes.

The measured Linux control restored the same native record on a Btrfs reflink and a cross-filesystem byte copy. The native stage had about 843 MB of logical data. The artifact had the same manifest after both attempts. This verifies the filesystem and native restore capability with controlled embeddings. Experiment admission, real model and tool access through the same isolated attempt, and the signed observation boundary remain tracked in [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6). See the [Linux reflink contract](https://man7.org/linux/man-pages/man2/FICLONE.2const.html).

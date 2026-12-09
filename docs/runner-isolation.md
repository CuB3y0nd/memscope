# Verify offline Runner isolation

Run this check to verify that a local Docker Engine can enforce the Runner's offline execution restrictions and remove a container after completion or a deadline. Use a Linux host with cgroup v2, default Docker seccomp, and the repository's pinned Python and uv tooling.

1. Run the preflight from the repository root.

   ```sh
   ./scripts/check runner
   ```

2. Confirm that it prints `Offline Runner verified completion, deadline, and container cleanup.`

The command builds a fixed control image from a pinned Python base and runs its entry in disposable containers. Before the control writes to its workspace, it checks effective non-root identity, read-only root, absence of external network interfaces and routes, excluded host data and credentials, no added capabilities, no privilege escalation, and active seccomp filtering. It reads the cgroup limits for one CPU, 128 MiB of memory without swap, and 32 processes, then checks the 16 MiB temporary workspace. The overdue control starts a child process and reaches the three-second deadline. The host removes each container by its attempt ownership label and verifies its absence before reporting an outcome.

The preflight uses an offline fixture with no model or memory service. Live workload admission, the authorized model gateway, and recovery of an interrupted Worker require separate qualification. [Runner architecture](architecture.md#validate-and-apply-a-repair)

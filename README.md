<h1 align="center">MemScope</h1>
<h2 align="center">Debug Long-Term Memory in AI Agents</h2>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="#run-the-demo">Run the Demo</a> ·
  <a href="#four-memory-problems">Four Memory Problems</a> ·
  <a href="#why-memscope">Why MemScope?</a>
</p>

MemScope is a debugger for agents with persistent memory. It works with
your existing agent and memory backend to show where memories come from,
how they change, and which ones reach the model in later sessions.

A memory failure can begin in one conversation and surface several sessions
later. An agent can store a distorted version of what it learned, keep using
an outdated fact, or bring a valid memory into the wrong task. If the agent
writes its own outputs back into memory, those errors can compound.

Use MemScope to:

- **Catch potential faults early.** Run checks as memory changes so you
  can flag a problem before a later task uses the affected memory.
- **Investigate across sessions.** Follow the original input, memory
  versions, and what reached the model. Inspect the evidence in Workbench
  or have the AI Analyst investigate and propose a patch.
- **Verify a patch before approving it.** Replay tasks on isolated copies
  with and without the proposed change. Check whether it fixes the failure
  and preserves normal behavior before approving it on a registered test
  instance.

https://github.com/user-attachments/assets/1988f672-d78d-4111-b51f-227e55ffa61e

## Four Memory Problems

MemScope currently detects memory integrity violations and memory state
evolution errors.

- **Memory integrity violations.** A summary drops a key restriction, or a
  write treats an unsupported claim as fact. Trace the stored memory back
  to its source to see where the meaning changed.
- **Memory state evolution errors.** A correction leaves an outdated fact
  active, or a merge erases a still-valid exception. Compare versions to
  find which change left memory in the wrong state.
- **Memory utilization errors.** A correct memory is missed, dropped from
  context, or used in the wrong task. Follow what was retrieved, what
  reached the model, and what the agent did with it.
- **Cumulative behavioral drift.** Individually reasonable updates can
  add up to a change in behavior. When the agent writes its own outputs
  back into memory, mistakes can compound. Compare behavior across
  sessions and trace the feedback that shaped it.

## Why MemScope?

A general-purpose agent can look up a memory when a task goes wrong. The
result may be newer than what the model saw, and on some backends the
lookup itself can change what gets recalled next.

- **Proactive detection.** Check memory as it changes to flag potential
  faults before they affect a later task.
- **Non-interfering memory observation.** MemScope records existing memory
  writes, updates, and recalls. Investigations use the Journal without
  triggering extra recalls or changing live memory.
- **Cross-session evidence.** Trace recorded memory versions from their
  sources to the model inputs that used them.
- **Scalable checks.** Start with each new change and its linked evidence,
  then fetch more only when needed.
- **Isolated repair tests.** Compare the original and patched behavior
  from the same starting state to check the fix and catch regressions
  before approval.

## Run the Demo

### Frontend Preview (Windows and Linux)

Install **Node.js 26.13.1** and **pnpm 12.23.0** yourself and make sure both
are on your PATH. Run these commands from the repository root in PowerShell
or Command Prompt on Windows, or in your usual shell on Linux.

```sh
pnpm --dir web install --frozen-lockfile
pnpm --dir web demo
```

Open the printed address, usually [REPLAY on port 5712](http://127.0.0.1:5712/replay),
and choose Kestrel, Maple, or Cedar.
Open **Workbench** from REPLAY to follow the recorded traces, check outcomes,
findings, and comparisons. **Apply** plays back the recorded repair, and
**Retry question** reveals the agent's actual reply from that run. **Choose
another scenario** clears the recording from both views.

REPLAY plays at the original pace at 1×. Use **Speed** for 1.5×, 2×, or
2.5×. Workbench follows the same playback position.

The preview plays back real replies from the Benchmark Agent. It needs no
login, access token, Docker, Rust, Python, local models, or Credits. On Linux,
`./scripts/demo --frontend-only`
starts the same preview after dependency installation. Press Ctrl+C to stop it.

### Full Local Demo (Linux)

Watch a conversation unfold in **REPLAY** while MemScope investigates
what the Benchmark Agent remembers. The demo uses OpenAI Agents SDK,
Mem0, and local inference through llama.cpp.

#### Before You Start

- Use a Linux host with Docker Engine with Compose, Rust, Node.js,
  pnpm, and uv. Use the [pinned development tools](CONTRIBUTING.md#contribute-to-memscope).
- Install `llama-server` from llama.cpp and place the three pinned GGUF
  files in `~/.local/share/llama.cpp/models/`. [Model downloads](examples/benchmark-agent/README.md#before-you-begin)
- Sign in to Codex CLI with ChatGPT for the default demo. To use Kimi Code CLI, run `kimi login` and select it with `--provider kimi`. [Demo prerequisites](benchmarks/walkthrough/README.md#start)

#### Start a Conversation

Run the launcher from the repository root. It builds the demo and prints
the REPLAY link, the Workbench link, and a temporary access token.

```sh
./scripts/demo                  # Codex CLI
./scripts/demo --provider kimi  # Kimi Code CLI
```

1. Open **Workbench** and sign in with the printed token. Under **Settings →
   Models and Budget**, choose the model and reasoning effort independently
   for the Analyst and Reviewer.
2. Open **REPLAY**, choose a conversation, and select **Start simulation**.
   This authorizes online review of selected evidence using the saved profiles.
   The demo starts with **5 estimated Credits** for Codex or **24 unpriced
   calls** for Kimi, depending on the selected provider.
   A request already in progress can exceed its boundary.
3. Follow the conversation in **REPLAY** and open **Traces** in Workbench.
   If a **Finding** appears, open it to review the evidence and any proposed
   change. A verified comparison can offer **Apply** for the
   stopped test instance.

Press Ctrl+C in the launcher terminal to stop the demo. [Full walkthrough](benchmarks/walkthrough/README.md)

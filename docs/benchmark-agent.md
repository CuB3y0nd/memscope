# Benchmark Agent

The Benchmark Agent qualifies memory evidence on a pinned Mem0 OSS, Qdrant, SQLite, and llama.cpp stack. The application uses OpenAI Agents SDK Agent, Runner, lifecycle hooks, function tools, and SQLiteSession with an explicit OpenAI Chat Completions client. The replay guide covers the runnable development path. [Architecture](architecture.md#benchmark-agent-and-workloads) · [Replay guide](../examples/benchmark-agent/README.md)

## Run the same application

Development and demonstration use the application's JSON Lines task entry. The application accepts bounded request objects on standard input, returns a response with the request ID on standard output, and writes diagnostics to standard error. The MemScope Runner uses this entry from an independently restored cold baseline. The approved artifact identifies the application and its startup configuration. Worker-issued request IDs correlate task steps with captured root Runs after the Journal verifies both identity and scope. The model receives only the business inputs it needs. [Runner design](architecture.md#validate-and-apply-a-repair) · [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6)

Trusted preparation supplies HaluMem-Medium and STALE history, task dates where permitted, and the original conversation up to the declared cutoff. Historical ingestion preserves original messages, order, role, speaker, and known time. Static question answering stays separate from writing back a generated answer. Initial memory supplied by a protocol requires qualified exact native creation. For interactive workloads, preserve one arm's native state across steps and write back only the real answers or feedback that its approved protocol permits. A new arm, repetition, or attempt starts from its own restored baseline. [Benchmark evidence policy](benchmark-evaluation.md#prepare-a-real-workload)

The qualified restore starts at the end of historical ingestion with a fresh task session. Within an attempt, SQLiteSession retains only that history and session's conversation. Restoring a baseline that includes an ongoing task conversation also requires capturing and admitting its session database.

## Observe application boundaries

Attach the SDK to supported existing clients before handing them to application code. A Backend Adapter observes native reads and confirmed changes. An Execution Hook begins a task after the application's authentication boundary, captures actual requests and tool operations, and records the application's return, exception, or cancellation. The SDK observes the native OpenAI client and the application task and tool boundaries. It has no dependency on the Agents SDK. Cloud tracing is disabled in the example. [Python SDK](../python/sdk/README.md) · [Capture ADR](adr/0001-observe-at-target-boundaries.md)

The application declares where it placed the current recall. The SDK checks that position against the materialized OpenAI request and the original Mem0 result. Use this mapping only when the actual supported client request matches the assembly. When the client transforms the request or server-side context is opaque, report the limits of the observation. Each actual call gets its own invocation identity. The application owns the terminal result, which can combine multiple calls and tool results. [Journal contract](journal-contract.md#observation-fields)

At all boundaries, capture and delivery stay off the business critical path. Verify original call counts, arguments, values, exceptions, cancellation, and native state with capture enabled and disabled. Exercise blocked delivery, failed captures, and distinct invocations. Use lower-level hooks for specific evidence such as a verified commit receipt that a client wrapper cannot establish. [Delivery and acceptance](agents/delivery.md)

## Use actual business time

Preserve the original time of historical messages and the task reference date supplied by the workload. Verify that the native extraction client actually used the expected time. Verify the answer request separately. Keep native record timestamps and physical observation and receipt clocks. A timestamp added to native metadata alone does not establish which reference date the extractor used. [Mem0 time qualification](mem0-feasibility.md#verify-source-session-time-separately-from-native-record-time)

## Qualify Bash independently

The application starts with no tools. An approved private Unix socket grants Bash after the Sandbox passes its isolation checks. When Bash is available, the instructions give the model discretion to use available tools as needed. Both profiles use the same answer instructions about source, scope, historical time, and uncertainty. The Worker receives only the command and a bounded execution allowance. Cancelling the task closes its Sandbox connection. It runs each call in a disposable instance and returns the actual exit code, stdout, and stderr. Verify the operation, follow-up model request, and terminal task outcome independently. [Runtime qualification](runner-isolation.md#qualify-the-sandbox)

Agents SDK manages the turn count and dispatch while the application enforces an overall deadline and a separate Bash call limit. The task boundary, local answer client and controlled model proxy share a 180-second timeout, matching the walkthrough's per-response read budget; the replay retains its separate overall deadline. Runner acceptance must also verify the total deadline across an in-flight model request and teardown. [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6)

Compare tool-free and Bash-enabled profiles with the same eligible history, state, task, time, model, and independent expectation. Keep the Bash declaration, actual calls, errors, and cost visible. Use separate no-memory and independently sufficient-context controls when they resolve a specific question. An error in a shell command can cause a non-memory failure after the model receives the correct context. [Benchmark evidence policy](benchmark-evaluation.md#classify-the-recorded-result)

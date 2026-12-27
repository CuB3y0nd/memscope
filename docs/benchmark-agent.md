# Benchmark Agent

The Benchmark Agent qualifies memory evidence on a pinned Mem0 OSS, Qdrant, SQLite, and llama.cpp stack. The application uses OpenAI Agents SDK Agent, Runner, lifecycle hooks, function tools, and SQLiteSession with an explicit OpenAI Chat Completions client. The replay guide covers the runnable development path. [Architecture](architecture.md#benchmark-agent-and-workloads) · [Replay guide](../examples/benchmark-agent/README.md)

## Run the same application

Development and demonstration use the application's JSON Lines task entry. The application accepts bounded request objects on standard input, returns a response with the request ID on standard output, and writes diagnostics to standard error. The MemScope Runner uses this entry from an independently restored cold baseline. The approved artifact identifies the application and its startup configuration. Worker-issued request IDs correlate task steps with captured root Runs after the Journal verifies both identity and scope. The model receives only the business inputs it needs. [Runner design](architecture.md#validate-and-apply-a-repair) · [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6)

The local scenario supplies ordered user turns, session boundaries and optional
business dates. REPLAY generates follow-up questions from subject and topic.
The example application executes live replies and writes only the authored
user updates. Restored attempts use the same entry point and their own
Qdrant, Mem0 history and SQLiteSession state.
[Scenario format](../benchmarks/README.md#author-a-scenario)

## Observe application boundaries

Attach the SDK to supported existing clients before handing them to application code. A Backend Adapter observes native reads and confirmed changes. An Execution Hook begins a task after the application's authentication boundary, captures actual requests and tool operations, and records the application's return, exception, or cancellation. The SDK observes the native OpenAI client and the application task and tool boundaries. It has no dependency on the Agents SDK. Cloud tracing is disabled in the example. [Python SDK](../python/sdk/README.md) · [Capture ADR](adr/0001-observe-at-target-boundaries.md)

The application declares where it placed the current recall. The SDK checks that position against the materialized OpenAI request and the original Mem0 result. Use this mapping only when the actual supported client request matches the assembly. When the client transforms the request or server-side context is opaque, report the limits of the observation. Each actual call gets its own invocation identity. The application owns the terminal result, which can combine multiple calls and tool results. [Journal contract](journal-contract.md#observation-fields)

At all boundaries, capture and delivery stay off the business critical path. Verify original call counts, arguments, values, exceptions, cancellation, and native state with capture enabled and disabled. Exercise blocked delivery, failed captures, and distinct invocations. Use lower-level hooks for specific evidence such as a verified commit receipt that a client wrapper cannot establish. [Delivery and acceptance](agents/delivery.md)

## Use actual business time

Preserve the original time of historical messages and the task reference date supplied by the workload. Verify that the native extraction client actually used the expected time. Verify the answer request separately. Keep native record timestamps and physical observation and receipt clocks. A timestamp added to native metadata alone does not establish which reference date the extractor used. [Mem0 time qualification](mem0-feasibility.md#verify-source-session-time-separately-from-native-record-time)

## Qualify Bash independently

The application starts with no tools. An approved private Unix socket grants Bash after the Sandbox passes its isolation checks. When Bash is available, the instructions give the model discretion to use available tools as needed. Both profiles use the same answer instructions about source, scope, historical time, and uncertainty. The Worker receives only the command and a bounded execution allowance. Cancelling the task closes its Sandbox connection. It runs each call in a disposable instance and returns the actual exit code, stdout, and stderr. Verify the operation, follow-up model request, and terminal task outcome independently. [Runtime qualification](runner-isolation.md#qualify-the-sandbox)

Agents SDK manages the turn count and dispatch while the application enforces an overall deadline and a separate Bash call limit. The task boundary, local answer client, controlled model proxy, restored gateway and source simulator share a 600-second generation budget, covering measured cold model loading. The embedding boundary has a separate 30-second budget. Restored workloads reserve both per task and have separate bootstrap and capture-drain time. Source capture and comparison supervisors keep their separately configured outer deadlines. Online Analyst calls retain their own operator budget. Runner acceptance must also verify the total deadline across an in-flight model request and teardown. [Runner acceptance](https://github.com/CuB3y0nd/memscope/issues/6)

Compare tool-free and Bash-enabled profiles with the same eligible history, state, task, time, model, and independent expectation. Keep the Bash declaration, actual calls, errors, and cost visible. Use separate no-memory and independently sufficient-context controls when they resolve a specific question. An error in a shell command can cause a non-memory failure after the model receives the correct context. [Benchmark evidence policy](benchmark-evaluation.md#classify-the-recorded-result)

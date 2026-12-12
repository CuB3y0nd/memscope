# Reference Target design

The Reference Target qualifies memory evidence on a pinned Mem0 OSS, Qdrant, SQLite, and Ollama stack. It is a small Python application with a native memory client, context builder, and bounded model and calculator loop. The replay guide covers the runnable development path. [Architecture](architecture.md#reference-target-and-benchmark-workloads) · [Replay guide](../examples/reference-agent/README.md)

## Run the same application

Development, demonstration, and Runner use the same JSON Lines task entry. The application accepts bounded request objects on standard input, returns a response with the request ID on standard output, and writes diagnostics to standard error. An independently approved Runner freezes the existing application and startup configuration with the baseline artifact. Worker-issued request IDs correlate task steps with captured root Runs when the Journal can verify both identity and scope. The model receives only the business inputs it needs. [Runner design](architecture.md#validate-and-apply-a-repair)

Trusted preparation supplies HaluMem-Medium and STALE history, task dates where permitted, and the original conversation up to the declared cutoff. Historical ingestion preserves original messages, order, role, speaker, and known time. Static question answering stays separate from writing back a generated answer. Initial memory supplied by a protocol requires qualified exact native creation. For interactive workloads, preserve one arm's native state across steps and write back only the real answers or feedback that its approved protocol permits. A new arm, repetition, or attempt starts from its own restored baseline. [Benchmark evidence policy](benchmark-evaluation.md#prepare-a-real-workload)

## Observe application boundaries

Attach the SDK to supported existing clients before handing them to application code. A Backend Adapter observes native reads and confirmed changes. An Execution Hook begins a task after the application's authentication boundary, captures actual requests and tool operations, and records the application's return, exception, or cancellation. The SDK uses the same observations for framework and custom applications. Keep framework-specific compatibility tests separate from the reference entry. [Python SDK](../python/sdk/README.md) · [Capture ADR](adr/0001-observe-at-target-boundaries.md)

A Context Builder can map exact text spans in the submitted message list to the native retrieval objects and original slots that supplied them. Use this mapping only when the actual supported client request matches the assembly. When the client transforms the request or server-side context is opaque, report the limits of the observation. Each actual call gets its own invocation identity. The application owns the terminal result, which can combine multiple calls and tool results. [Journal contract](journal-contract.md#observation-fields)

At all boundaries, capture and delivery stay off the business critical path. Verify original call counts, arguments, values, exceptions, cancellation, and native state with capture enabled and disabled. Exercise blocked delivery, failed captures, and distinct invocations. Use lower-level hooks for specific evidence such as a verified commit receipt that a client wrapper cannot establish. [Delivery and acceptance](agents/delivery.md)

## Use actual business time

Preserve the original time of historical messages and the task reference date supplied by the workload. Verify that the native extraction client actually used the expected time. Verify the answer request separately. Keep native record timestamps and physical observation and receipt clocks. A timestamp added to native metadata alone does not establish which reference date the extractor used. [Mem0 time qualification](mem0-feasibility.md#verify-source-session-time-separately-from-native-record-time)

## Qualify calculation without shell access

The calculator supports a fixed set of bounded numeric operations and explicit date differences. It uses only supplied operands, and its operation evidence records what the tool actually received and returned. A tool-enabled task can issue a follow-up model request carrying the result. Check the actual invocation and the final task outcome independently. Running arbitrary model-generated code requires its own approved strong isolation and cleanup evidence. [Runtime qualification](runner-isolation.md)

Compare direct and calculator profiles with the same eligible history, state, task, time, model, and independent expectation. Keep the tool declaration, actual calls, errors, and cost visible. Use separate no-memory and independently sufficient-context controls when they resolve a specific question. A calculation failure after correct context can be a non-memory failure. [Benchmark evidence policy](benchmark-evaluation.md#classify-the-recorded-result)

# Reference Target design

The Reference Target qualifies memory evidence on one real Mem0 OSS, Qdrant, SQLite, and Ollama stack. It runs prepared workload inputs through the same native agent entry and observation boundaries. Use this page to choose capture boundaries and qualify an integration. Follow the replay guide to run the local preview. [Architecture](architecture.md#reference-target-and-benchmark-workloads) · [Replay guide](../examples/reference-agent/README.md)

## Reference workload

HaluMem-Medium supplies extraction, update, and task scenarios. STALE qualifies a second historical input format using the same Target. Ingest each original, allowed session through the declared native boundary. Preserve speaker, original time, and message order. Pass only prepared inputs and a scoped opaque execution identity. Rule sources, independent labels, and evaluation bindings stay on the trusted side. Use separate native controls to check repeated same-session appends, exact version changes, and failures. [Benchmark evidence policy](benchmark-evaluation.md) · [Continued conversations](production-memory.md)

The local preview uses LangChain with `ChatOllama`. Direct replay is the baseline question-answering profile. A tool-enabled profile uses `create_agent` and a Bash container for an approved tool workload. Tool outcomes enter the memory evidence chain through the existing application and provider boundaries. Its scope is the pinned local integration. The design qualifies one application entry. Deterministic SDK tests use LangChain with Qdrant local mode and PydanticAI with an independent SQLite integration. [Framework compatibility checks](../tests/integration/frameworks/README.md) · [Verified local development](development.md)

Historical replay and a limited feedback workload share the same Target entry. For feedback, keep one run arm's native state across multiple tasks and write back actual allowed results in the declared order. Start every independent arm, repetition, and retry from its own restored baseline. Qualify that protocol and dataset alongside Runner isolation and independent evaluation, before formal testing. Keep the original tool and task behavior on every arm. No synthetic replies are substituted for recorded history or actual feedback. [Runner and repair design](architecture.md#validate-and-apply-a-repair) · [Benchmark inputs](benchmark-evaluation.md#prepare-a-real-workload)

## Execution Hook integration

Place framework-specific integration in the Target, beside the existing execution code. The SDK and Core work with the same framework-neutral observations, source identities, and references. Assign one Run ID at the real task entry, after trusted authentication, and record the effective configuration. Correlate the model invocations and tool operations within that Run, passing the identity explicitly across process or Worker boundaries. Record the final Task Output, failure, or cancellation at the application's task exit. [Architecture](architecture.md) · [Capture ADR](adr/0001-observe-at-target-boundaries.md) · [Shared contract ADR](adr/0004-share-core-across-transports.md)

Use the closest supported framework or application integration point for correlation.

| Target | Integration point |
| --- | --- |
| LangChain `create_agent` | Register `wrap_tool_call` for tool dispatch and return and `wrap_model_call` for model-call correlation. Use the corresponding sync or async hooks. [Custom middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom) |
| Direct LangGraph | Observe the existing model node and tool implementation, or register `wrap_tool_call` or `awrap_tool_call` on the existing `ToolNode`. [LangGraph workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents#agents) · [ToolNode source at 1.1.3](https://github.com/langchain-ai/langgraph/blob/1.1.3/libs/prebuilt/langgraph/prebuilt/tool_node.py) |
| PydanticAI | Register `hooks.on.tool_execute` to observe the tool function with validated arguments. Use `hooks.on.model_request` for model-turn correlation. [Hooks at 2.79.0](https://github.com/pydantic/pydantic-ai/blob/v2.79.0/docs/hooks.md) |
| External agent or custom application | Use an approved hook or an application-owned task, tool, or commit boundary. For serialized requests, use the existing client or a Target-owned model endpoint if the deployment exposes one. Record Coverage for those boundaries and leave opaque internals unknown. |

Framework events establish the call and result visible at the hook. Capture actual serialized request fields at the provider client boundary, and response fields as the client consumes them. A request observed before send establishes client-visible context, while server receipt requires evidence from the receiving side. Correlate the authorized fragments at their actual positions with the explicit mappings from context assembly to the native recall slots. Observe the Worker outcome at completion and a business mutation at its actual commit boundary, including asynchronous commits. Bind a tool request to the validated dispatch, the native outcome, and the result actually submitted on the next model invocation when each link is visible. [Answer client](../examples/reference-agent/replay/model/answer.py) · [HTTPX event hooks](https://www.python-httpx.org/advanced/event-hooks/) · [Mem0 capture](mem0-capture.md)

An observation wrapper calls or awaits the original handler once with its original arguments. It preserves the return value, exception, cancellation, and native effects. At the observation boundary, copy only bounded, authorized, already materialized fields to immutable values. Observe streams in their existing consumption order. Enqueue observations within event and byte limits for asynchronous delivery, without waiting for ingestion or analysis. Capture failures leave business behavior intact and record gaps where possible. The SDK adds zero retrieval, model, tool, or authorization calls. Investigations read the Journal and its indexes. [Capture ADR](adr/0001-observe-at-target-boundaries.md)

### Record task authentication

Call `record_start` at your application's existing task entry. Pass the issuer, opaque subject, and method from the authentication result that the application already accepted.

```python
from memscope import TaskAuthentication, TaskCapture

capture = TaskCapture(execution, session_id)
capture.record_start(
    question,
    authentication=TaskAuthentication(
        issuer=verified_issuer,
        subject=verified_subject,
        method=verified_method,
    ),
)
```

The deployment registers the approved issuer and method for the Execution Hook. Keep raw credentials in your authentication layer. Omit `authentication` when the caller has no verified identity or the integration has no grant for that evidence. The ordinary reference replay starts from a file and displays the caller as unknown. [Register the boundary](journal-contract.md#register-a-task-authentication-boundary)

### Verify task authentication

On Linux, start the pinned local Ollama runtime and prepare the HaluMem development case. Use a fresh output directory under `benchmarks/results/`. Run the control from the repository root. [Replay prerequisites](../examples/reference-agent/README.md)

```sh
mkdir -p benchmarks/results
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-halumem.json \
  --prepare benchmarks/results/authentication-input
./scripts/check journal --task-authentication \
  benchmarks/results/authentication-input/*/input.json
```

The control starts a disposable Journal and Qdrant, then runs the same prepared history and question with a fresh Mem0 store for each entry. Expect the file run to report unknown task authentication. Expect the socket run to record the subject mapped from the actual local peer. Each run verifies its original recall link from the Journal. The test socket is a local qualification control. Application integrations use their existing authentication boundary.

### Capability registration and Coverage

Core reads the same trusted deployment configuration used to qualify the integration. It identifies the registered Evidence Source, pinned backend or framework version and configuration, approved event fields, verified operation semantics and conditions, and applicable Target, environment, and data scope. The Backend Adapter registers native operations and their receipt semantics. Execution Hooks register observable task, provider, tool, and business boundaries. The Runner registers real task entry points, supported interventions, and isolated execution conditions. Observation grants and intervention authorization are independent. Requalify a capability when its version, effective configuration, or scope changes. Capability matching uses the registered configuration at deployment and the evidence available to Core for each check, with no runtime capability RPC or plugin ABI. [Access, retention, and recovery](architecture.md#access-retention-and-recovery) · [Journal contract](journal-contract.md)

Core applies the relevant permissions and registered conditions, then checks the actual evidence required by the check. Evaluate Coverage separately by source, Run, operation, and field. A recorded tool request, a captured return, and a verified native commit can have different Coverage in one Run. Policy omissions, redaction, truncation, missing mappings, and delivery gaps can leave a required field unusable. Mark a check Inconclusive when evidence is insufficient. Best-effort delivery gives Complete Coverage only where the capture contract and evidence establish completeness for the declared scope. [Capture ADR](adr/0001-observe-at-target-boundaries.md) · [Independent evaluation](architecture.md#diagnose-with-independent-evidence) · [Glossary](../GLOSSARY.md)

## Tool-enabled replay profile

Keep the framework, provider client, response validation, and tool definitions inside the Reference Target. The SDK consumes ordinary framework-neutral observation data. The pinned replay can grant Bash for a specific workload. It forwards size-bounded requests to the local Worker and reports observed dispatch, exit status, output limits, errors, and timeouts. Use a disposable workspace and pass neither production data nor evaluator files or credentials to the command environment. Verify isolation and actual cleanup before releasing a Worker slot. [Reference Target entry](../examples/reference-agent/run.py) · [Tool replay guide](../examples/reference-agent/README.md#run-with-isolated-bash)

Bash replay qualifies a tool boundary. The full experiment Worker must independently qualify cold restore, the registered task entry, native edits and checks, gateway, resource ledger, and isolation. When comparing a tool-enabled replay with direct execution, retain original task inputs and report all configuration differences, effective prompts, and actual provider requests. A changed answer by itself does not establish a memory fault. [Runner and repair design](architecture.md#validate-and-apply-a-repair) · [Benchmark evaluation](benchmark-evaluation.md)

## Evidence and acceptance gate

The replay reads the original user context and tool results from the actual Ollama requests. The Ollama request format omits the framework's tool message identifier, so the Bash tool returns the call identifier with the Worker receipt. The verifier checks both identity and receipt content in the follow-up request. The preview Journal accepts one context event and one result event per Run. The replay stores the Worker receipts and subsequent request fields in the private trace. Treat command completion and the final answer as Observed Facts. Review the independently held expectation separately. The local trace qualification establishes evidence paths. Formal check results require the approved MemSpec binding and real subject evidence. [Answer client](../examples/reference-agent/replay/model/answer.py) · [Journal contract](journal-contract.md#observation-fields) · [Independent evaluation](architecture.md#diagnose-with-independent-evidence)

1. Compare capture on and off with a deterministic model and identical disposable starting state. Check native call counts, arguments, results, exceptions, and committed effects. Exercise invalid arguments, duplicate delivery, tool and provider failures, timeouts, cancellation, and a blocked capture queue. Verify workspace persistence within a Run, isolation between Runs, network and filesystem restrictions, resource limits, and cleanup with disposable fixtures. [Compatibility check](../tests/integration/frameworks/README.md) · [Delivery and acceptance](agents/delivery.md)
2. On a frozen local case with an independent expected answer, require the pinned model to choose Bash, the Worker to execute it, the next actual provider request to carry the observed result, and the final response to meet the existing answer schema and independent check. Record tool selection, execution outcome, follow-up request, task correctness, and Evidence Coverage separately. Keep evaluator inputs outside the Target and command sandbox. [Feasibility gates](roadmap.md)
3. Replay the smallest public case relevant to the memory or execution boundary under test. Compare against the direct-answer control on equivalent disposable state with the same approved history, question and date, principal, memory configuration, retrieval and selection policy, pinned model weights, generation settings where supported, and independent evaluation. Record effective payload settings and any tool prompt or response-format differences. Use a framework run with tools disabled if the comparison needs to distinguish the effect of the framework from the effect of tool access. Review serialized requests, native effects, origin links, and failed Runs. Mark an affected check Inconclusive when its required evidence is missing. Apply the same gate to a replacement candidate. [Benchmark replay](../examples/reference-agent/README.md) · [Benchmark evidence policy](benchmark-evaluation.md) · [Feasibility gates](roadmap.md)

Use deterministic framework compatibility tests to preserve the same SDK semantics. Verify that unsupported hook fields yield a reported gap, and keep compatibility results separate from live benchmark evidence. [Execution Hook integration](#execution-hook-integration) · [Framework compatibility checks](../tests/integration/frameworks/README.md)

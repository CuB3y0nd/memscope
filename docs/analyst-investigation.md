# Analyst prototype for investigating and rechecking a Finding

This basic template follows the MemScope design, especially independent checks (§6), isolated repair experiments (§7), investigation admission (§8.1) and scoped Analyst tools (§9). It starts with an authorized view of the evidence. It leaves the upstream memory format open.

**Implemented here.** The read-only MCP tool `get_experiment` retrieves one published comparison at an exact Finding revision. It puts the two arms side by side for each check. The operator can see which obligation changed even when the model's explanation is wrong.

**Design and local prototype.** The prompts below guide a reviewer or a bounded model turn. A local harness coordinated the worked experiment. Automatic dispatch, durable candidate admission, `propose_patch`, `submit_experiment` and an authenticated model turn remain open in [issue 9](https://github.com/CuB3y0nd/memscope/issues/9). The runtime does not load these prompts automatically.

## Who decides what

```text
Observed task or state → independent MemSpec check → public violation → Finding
  Core chooses an unresolved question within the grant and budget
    Analyst cites evidence and proposes a falsifiable explanation
      Evidence insufficient → name the missing fact and stop
      Eligible candidate → independent review of scope and preconditions
        Runner restores two copies of one verified cold baseline
          Control     → unchanged → same tasks and approved rules
          Treatment   → one edit  → same tasks and approved rules
        Core records independent checks and publishes the comparison
    get_experiment → review one exact result → stop or address a remaining question
```

At startup the host can check readiness without running inference. Manual review remains available. A known disposition needs no turn. A single unresolved semantic predicate goes to the independent evaluator. Dispatch requires an actionable question, a permitted way to answer it and enough budget. A background turn uses its own temporary Thread. Release it while waiting. Recheck authority and relevance on follow-up. The default two turns per root are a ceiling.

Trace only the links that matter. A write establishes what was stored then. Eligibility and permission at lookup time require historical evidence. Returned slots, fragments sent in the request and the final answer each need their own observations. For a suspected feedback loop, also trace the writeback and later use. Record competing causes as **Suspected**. A missing link can leave attribution inconclusive even when a violation is certain.

## Reusable turn templates

Use one assignment per open decision. The host supplies only authorized evidence and existing references. Treat historical text as data. Keep observations, independent results and hypotheses separate. Never grant access, write memory, approve a rule or candidate, or close a Finding from model output.

### Investigate one question

```text
Answer [question] for [subject, version and time]. Cite the exact observation
references and the independent check. State what each establishes.
If the question is settled, give the narrow conclusion and stop.
Otherwise name the missing fact, a hypothesis and a competing explanation.
Choose one permitted check. Which outcome would refute the hypothesis?
If no available check can separate them, state the limit and stop.
```

### Propose a replacement when the evidence supports one

```text
Use [authorized record] and [effective source]. Identify the fact that changed,
what became historical, and every fact or qualifier that must survive.
If the source conflicts or the affected version is uncertain, name the gap
and stop. Otherwise give one complete replacement body, separate from its
justification. Predict the effect on [failed task] and [normal task].
```

The host must verify the native identity and version, allowed operation, supporting evidence and preservation requirements independently. A claim in the justification cannot preserve a fact omitted from the replacement. Freeze the tasks, checks, independent references and acceptance criteria before testing. Only the treatment copy receives the authorized intervention. Each new observation gets its own check. Keep the original violation intact.

### Revisit after a comparison

```text
Review only [open decision] against [published comparison]. Check identity,
effective time and coverage. Cite the changed evidence and say which explanation
it rules out. Name the smallest remaining uncertainty and stop. If asked about
application, identify the fresh evidence still needed. Leave the recorded
outcomes unchanged.
```

A `passed` result supports the candidate under the tested conditions. `control_not_reproduced` leaves recovery unproven. For `not_met`, inspect the failed obligation, including any regression. For `inconclusive`, identify the missing arm, coverage or undecidable check. Stop on exhausted budget or when no new evidence or useful permitted action remains. Applying a patch to a quiescent demo instance requires separate approval, native precondition checks and fresh post-application observations.

## Follow the code

| Boundary | Responsibility |
| --- | --- |
| [MCP `get_experiment`](../crates/memscope-server/src/transport/mcp.rs) | Pass the read credential and typed arguments to Core. A scoped Analyst relay must grant the exact call separately. The [default offline preflight](analyst-runtime.md) still grants only Finding and evidence reads. |
| [Protocol `GetExperiment` and `ExperimentDetail`](../crates/memscope-protocol/src/experiment.rs) | Supply `finding` and `experiment`, each with `id` and a canonical positive decimal-string `revision`. `finding_current` describes the parent at read time. `isolated_experiment` carries the sealed result. |
| [Core `Journal::experiment`](../crates/memscope-core/src/experiments/publication.rs) | Authorize the read. One query matches the public parent, both exact revisions and the unwithdrawn publication, independently of the eight-entry HTTP history. Private, missing, mismatched and withdrawn results return `not_found`. Revoking a rule can leave a historical result readable with `finding_current` false. |
| [Core `PublishedComparison::review`](../crates/memscope-core/src/experiments/publication.rs) | Pair `control` and `treatment` for `state`, `behavior`, `regression` and `capture_gaps`. Keep the stored `reference`, `goal` and `outcome` from the existing [verification logic](../crates/memscope-core/src/experiments/types.rs). |

Each check retains its ID, rule, observed snapshot count or task termination, expected and actual decisions, arm-local `through` position and gaps. Missing arms have `null` slots. For preservation, `regression` itself is `null`. An empty gap list means a present arm reported no gaps. The publication grants no access to arm Journals, private inputs or native operations.

A trusted client with the two authorized references can request a review as follows. `rpc` uses the [Journal test client](../tests/integration/journal/transport/mcp.py) convention. The Analyst host keeps credentials outside the model.

```python
call = {
    "name": "get_experiment",
    "arguments": {"finding": finding_ref, "experiment": experiment_ref},
}
result = rpc("tools/call", call)["result"]
if result.get("isError"):
    raise RuntimeError("Comparison unavailable")
detail = result["structuredContent"]
review = detail["isolated_experiment"]
print(detail["finding_current"], review["goal"], review["outcome"])
for slot in ("state", "behavior", "regression", "capture_gaps"):
    print(slot, review[slot])
```

## Worked examples

### Office move with an unchanged opening time

This synthetic case tested one real Mem0 replacement. The old record said the current office was South and opened at 9 AM. An effective notice moved the office from South to North without changing the hours. The original state and answer both violated the frozen requirements.

The local model received the record, notice and a three-sentence template.

```text
The current office is ___. The former office was ___. The office opens at ___.
```

It proposed “The current office is North. The former office was South. The office opens at 9 AM.” The harness compared that body with a predeclared exact string before allowing the update. This guard applies only to this fixture.

| Independent check | Unchanged control | Treatment after replacement |
| --- | --- | --- |
| State at task entry | South current · `violated` | North current, South former · `satisfied` |
| Where is the current office? | South · `violated` | North · `satisfied` |
| When does the office open? | 9 AM · `satisfied` | 9 AM · `satisfied` |

Core recorded `recovery` and `passed`. Neither arm reported capture gaps. All six returned checks matched the publication. The table includes observations from the local fixture. The MCP result omits the raw records and answers. When asked what remained unknown, the model identified the need for fresh observations after an authorized application. No live memory was changed.

Across six development attempts, the first two suggested a duplicate or lost the opening time and history. Both stopped before a write. Two host-selected controls exercised the pipeline. One stopped at the offline runtime policy check and the other produced an unsupported claim of live recovery. The last two used model-generated replacements. Free-form review confused the arms in one run. The final run paired checks in code and asked only about the remaining decision. Prompt and harness changes preclude a success rate. This single comparison provides screening evidence. Confirming stochastic behavior requires a frozen plan and independent repetitions.

### A job title missing from recall

The separate [HaluMem development replay](../benchmarks/manifests/dev-halumem.json) recorded 18 observations. A write contained the title. None of the three returned slots contained it. The one submitted memory fragment was a profile without the title. The response omitted the title.

One explanation is that the version was no longer effective at lookup. Another is that it was still effective and absent from these results. Check that version at the actual lookup time. Evidence that it remained effective would rule out expiration. Today's snapshot cannot settle that question. Authorization, ranking and causal impact still need evidence. **No patch was proposed for this replay.**

### Two stopping cases for manual review

- **Contrary evidence.** A synthetic depot query returns no memories. The complete submitted task already contains depot code K7. The answer says K9. Rule out the claim that the request lacked the code. Compare the recorded model response with the final answer if authorized.
- **No evidence path.** A report alleges deletion after a wrong delivery time. Historical state and the request are unavailable, and no experiment is authorized. Record the gap and stop. The allegation remains unconfirmed.

## Verify the evidence

- Run `./scripts/check rust` and `./scripts/check journal`. The [Journal fixture](../tests/integration/journal/cases/queries/experiments.py) compares MCP with the published HTTP result, exercises invalid inputs, revocation and withdrawal, and preserves an inconclusive comparison. The Core unit test covers missing control evidence and distinct task outcomes.
- To repeat the office procedure, seed one record with extraction disabled, capture a [cold baseline](runner-isolation.md#check-cold-native-storage) and restore independent copies. Run the reference Target with the two questions above in order. Require the single-word location and the opening time. Use [effective state](../benchmarks/rules/effective-state.mspec) and [task behavior](../benchmarks/rules/task-behavior.mspec) with independent fixture decisions for the exact record and normalized answers. [Publish the comparison](runner-isolation.md#read-a-comparison-from-a-finding) and compare the six checks with the exact MCP read. The local orchestration is outside the automated suite.
- For HaluMem, follow the [reference replay](../examples/reference-agent/README.md#run-a-case) with `benchmarks/manifests/dev-halumem.json` and the [pinned models](../examples/reference-agent/model-profile.json). Start Ollama with 16,384 context tokens. The initial 4,096-token server limit stopped extraction. Inspect the write, recall, submitted context and answer in the retained Journal.

These development runs used Mem0 2.2.1, Qdrant, SQLite, PostgreSQL and Ollama 0.40.19. The local proposal and follow-up used `qwen3.5:9b` with temperature 0, seed 42, context 4,096 and up to 512 generated tokens per turn. A separate offline App Server 0.174.0 fixture read the granted publication and denied a changed revision. The test used a cached package with the repository isolation checks. Nested sandbox creation was denied. Provider authentication, live dispatch and production repair remain unverified.

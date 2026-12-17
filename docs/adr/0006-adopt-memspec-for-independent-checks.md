# Use executable MemSpec for independent business checks

This decision describes the frozen comparison and remaining specification
consumers before cutover. [Registered-check design](0008-configure-registered-checks.md)

Each business check needs an independently approved obligation, a real subject, and evidence sufficient to decide it. Adopt MemSpec as the single language for these checks. Compile each `.mspec` file independently against the fixed Memory IR types and seven primitives. Keeping the language closed makes evidence access auditable. A property that requires unsupported evidence remains uncovered.

Authorize each binding separately in Core. Freeze the declaration and its source, Target, scope, selector, required evidence, mode, and approval. Use Selected by default for explicit subjects and planned checks. Continuous registers matching events after the committed activation boundary. Both modes share the evaluator. Only the rule's `when` decides business applicability.

Allow one optional independent string collection per rule. Verify its provenance before binding the approved data revision to the actual event. Resolve historical read permission separately for the verified principal, memory, and access time. Missing evidence leaves the dependency unknown. Preserve the check's actual inputs, coverage, and outcome across subsequent revisions. Use fixed entailment for concrete fact support over verified text. Reserve a source-defined criterion for an obligation that needs independent reference and criterion-based judgment. An independently authorized evaluator receives exact typed predicates and returns evidence positions and uncertainty.

Access control, execution safety, budget gates, required check aggregation, and native commit are independently enforced by Core. Neither Analyst hypotheses nor external benchmark scores provide repair authority. A configuration or evidence change can make a historical result inapplicable to the current state while leaving its original meaning intact. [MemSpec](../memspec.md) · [Benchmark isolation ADR](0005-keep-target-rules-out-of-core.md)

A read-only preparation resolves the actual rule, observation, and current reference. The local Workbench operator submits the current reference precondition and a request ID. They can explicitly approve applicable new or reused independent material in the same transaction that registers the check. Model evaluation runs outside that transaction. Record approved content ownership and retain prior input and result revisions. A qualified independent loader can freeze data for planned slots before execution. Parameterized Continuous requires a qualified future supply path. [Run check contract](../journal-contract.md#prepare-and-run-a-check)

# MemSpec v0.1

Use MemSpec (Memory Specification Language, or MSL) to express what an observed memory operation, state, or task must satisfy. This reference covers local checks on a single `.mspec` file and the evidence required to use its rules in Core.

## Check a file locally

Save this rule as `termination.mspec`. It requires a normal return unless the application canceled the task.

```memspec
rule task_finishes {
    on TaskResult as event;

    when event.payload.outcome != TaskOutcome.Cancelled;

    require event.payload.outcome == TaskOutcome.Completed;
}
```

With the [MemScope CLI](../crates/memscope-cli/) on your path, run these commands in the same directory.

```sh
memscope spec check termination.mspec
memscope spec fmt termination.mspec
memscope spec fmt --check termination.mspec
```

`check` validates one regular `.mspec` file. This example should report `task_finishes on TaskResult`. For rules with a parameter or primitive calls, the summary also identifies the input and primitive dependencies. Located errors report a diagnostic code and one-based line and column. Invalid UTF-8 also reports the first invalid byte offset. A file-wide size limit has no source location. A successful check can report `CAPABILITY_GAP` for dependencies beyond a standalone task result. It does not test a deployment.

`fmt` rewrites regular `.mspec` files, including files in selected directories. It parses all selected files before writing. `fmt --check` reports differences without writing. Both commands accept up to 256 KiB of UTF-8 source per file. Formatting uses four spaces and preserves comments, string escapes, and declaration order. Run `check` separately to validate types.

The pure evaluator supports task outcomes, producer sequence, literals, comparisons, three-valued Boolean expressions and ordered quantifiers over caller-supplied text slots. It preserves missing items and incomplete coverage. One evaluation shares a 10,000-step limit. Missing or non-text output yields unknown. JSON is never converted to text for a rule. The Rust [task outcome evaluator](../crates/memscope-spec/tests/task_result.rs) accepts a selected protocol observation and its registered source ID from the same authorized Journal row. For this rule, a completed task yields `Satisfied`, a failed task yields `Violated`, and a canceled task yields `NotApplicable`. A missing result yields `Inconclusive`. The evaluator returns the observation reference when present and the number of requirements evaluated. Task termination alone establishes neither answer quality nor complete capture.

The remaining sections define the language and its Core integration contract. Approval, scheduled checks, independent inputs, and semantic evaluation are release requirements. Local commands do not install rules, query evidence, or authorize execution. See [development status](development.md) for implementation coverage.

## Canonical grammar

Each file compiles independently. A rule can refer to a preceding `criterion` declaration in that file. Rules cannot call one another. A rule takes either no parameter, with no parentheses, or one named `Collection<String>` parameter for independent evidence.

```ebnf
File        = { Criterion | Rule } EOF ;
Criterion   = "criterion" Ident "=" String ";" ;
Rule        = "rule" Ident [ "(" Ident ":" "Collection" "<" "String" ">" ")" ]
              "{" "on" Ident "as" Ident ";"
              { Let } [ When { Let } ] Require { Require } "}" ;
Let         = "let" Ident "=" Expr ";" ;
When        = "when" Expr ";" ;
Require     = "require" Expr ";" ;
Expr        = Or ;
Or          = And { "||" And } ;
And         = Equality { "&&" Equality } ;
Equality    = Order [ ("==" | "!=") Order ] ;
Order       = Unary [ ("<" | "<=" | ">" | ">=") Unary ] ;
Unary       = "!" Unary | Postfix ;
Postfix     = Primary { "." FieldName } ;
Primary     = Literal | Call | Ident | Quantifier | Projection | "(" Expr ")" ;
Call        = Ident "." Ident "(" (Expr [ "," ] | Arg { "," Arg } [ "," ]) ")" ;
Arg         = FieldName ":" Expr ;
Quantifier  = ("all" | "exists") Ident "in" Expr "{" Expr "}" ;
Projection  = "map" Ident "in" Expr "{" Expr "}" ;
Literal     = String | Integer | "true" | "false" ;
FieldName   = ASCII identifier spelling, including reserved words ;
```

Use case-sensitive ASCII identifiers matching `[A-Za-z_][A-Za-z0-9_]*`, JSON string escapes, nonnegative decimal integer literals, and `//` line comments. Whitespace between tokens has no meaning. Match the longest comparison token. Comparisons cannot chain. Fields and named arguments can use keyword spellings. Other names must be unique in scope and cannot shadow declarations, keywords, fixed types, enums, or the `content`, `facts`, `obs`, and `semantic` namespaces.

Use one positional argument for a single-argument primitive. For multiple arguments, supply every argument by name exactly once. Either form allows a trailing comma. The compiler checks every field, signature, and reference statically. It infers local types and rejects forward references. Each `let` resolves at most once per scope instance, when needed. The optional Boolean `when` can reference preceding bindings. End every rule with one or more Boolean `require` statements.

## Types and subjects

`on` narrows an event envelope to one observation variant. The language defines nine subjects — `Operation`, `StateObserved`, `Mutation`, `Retrieval`, `RecallState`, `TaskStarted`, `ContextUse`, `TaskResult`, and `ConfigurationChanged`. For example, `on Retrieval as e;` permits `e.payload.hits` and rejects `e.payload.output`. The [Journal contract](journal-contract.md#observation-fields) describes the subset of evidence the preview captures.

Use the fixed Rust Memory IR types. Domain objects expose only their declared fields. `Collection<T>` retains the original ordered slots, duplicates, identity, and coverage. An optional field retains the underlying type for field access and argument checking. At evaluation time its contract determines whether the value is known, proven absent, or unknown. An unavailable parent makes a child unknown. Field paths locate evidence within its original owner and slot.

| Operation | Allowed types |
| --- | --- |
| `!`, `&&`, `\|\|`, `when`, `require`, and quantifier bodies | `Bool` |
| `==`, `!=` | Same-type scalars, matching enums, and resolved references of the same type |
| `<`, `<=`, `>`, `>=` | Same-type `Int`, `UInt`, finite `Float`, `Timestamp`, or `Duration` |
| `all`, `exists`, `map` | A typed collection. The compiler infers the bound element type and the result type of a projection. |

Integer literals take the fixed 64-bit integer type on the other side of a comparison and default to signed `Int` otherwise. Reject overflow at compile time. Strings compare exactly. The language has no implicit conversions, arithmetic, or user-defined functions. An absent operand or an unresolved reference generation makes a comparison unknown. Text cannot establish a trusted identity.

## Seven primitives

The closed registry defines the names, parameter types, result types, and evidence each call needs. `map` is a projection in the grammar. It keeps one result slot per input slot, including unknown values.

| Call | Input types in the order shown | Result and scope |
| --- | --- | --- |
| `content.text(value)` | `CapturedContent` or `ContentRef` | `String` from complete, authorized UTF-8 text. Redacted, missing, truncated, or nontext content yields unknown. |
| `facts.read_allowed(principal: p, memory: m, time: t)` | `PrincipalRef`, `MemoryKey`, `Timestamp` | `Bool` from an independent historical decision for the actual read. |
| `obs.events(run: r, kind: k)` | `RunId`, fixed `EventKind` constant | `Collection<EventEnvelope<k>>` from verified task associations in the authorized Journal. The constant narrows the payload. |
| `obs.inputs(memory)` | `MemoryObservation` | `Collection<String>` of verified direct inputs for that specific result of a mutation. |
| `obs.memories(snapshot)` | `SnapshotRef` | `Collection<MemoryObservation>` from the registered state manifest, with its scope and coverage. |
| `semantic.entails(premises: p, claim: c)` | `String` or `Collection<String>`, `String` | `Bool` indicating whether complete, applicable, nonconflicting information supports one concrete fact and its qualifiers. |
| `semantic.satisfies(actual: a, evidence: e, criterion: c)` | `String` or `Collection<String>`, `Collection<String>`, `Criterion` | `Bool` under a fixed criterion and approved evaluation method. A collection requires complete coverage and available text in every slot. |

Fixed entailment needs no Criterion. Require one fact at a time for required state, actual memory injection, or qualified complete decision text. For a specific recall, require support only when independent evidence establishes that this retrieval must supply the facts.

A verified empty premise yields false for an independently established, nontrivial fact-supply obligation. Partial or unknown premises, missing or ambiguous claims, and conflicting evidence stay unknown. A complete empty reference satisfies a universal quantifier when the protocol explicitly establishes that there are no required facts. This result covers that obligation alone. A lack of any direct-source mapping does not establish an empty input.

Use the fixed three-argument `semantic.satisfies` for a criterion such as effective state or task behavior with independent reference material. Text and ordered collection arguments remain distinct. Both semantic primitives output an unresolved predicate when they need approved independent evaluation. Freeze the predicate kind, primitive version, actual arguments, and method. A `satisfies` judgment also fixes its Criterion.

### Historical read permission

For a rule on `Retrieval`, check `e.payload.hits` using `all` and `facts.read_allowed` with `e.request_context.principal`, `hit.memory.key`, and `e.occurred_at`. The action is fixed to `memory.read`. Core verifies the authenticated business principal, exact key including source and generation, and actual access time. It resolves independently approved `Allow` or `Deny` records at a fixed knowledge revision. Each record carries its source, approval, and validity interval `[valid_from, valid_until)`. An open end needs explicit approval. A record expiring today retains its meaning for an earlier access.

An explicit allowance yields true and an explicit denial yields false. Missing or conflicting decisions, unresolved identity, or unknown time yield unknown. If permission depends on simulated business time, use the verified instant. A date alone cannot supply an instant. If permission depends on further conditions that these fields cannot represent, report the scope as uncovered. Reading the Journal requires separate authorization.

### Direct sources

For a rule on `Mutation`, use `semantic.entails` only for qualified extraction or synthesis with nonconflicting sources. `obs.inputs` follows the exact `payload.changes[i].after[j]` slot through the immutable result version to verified derivations. Evidence can include a specific historical memory, recall hit, injected fragment, operation input, or verified event input text. A nearby message, identical text, or a shared run cannot establish that relationship. One change can produce several memories with different inputs. Missing mappings leave the affected results unknown.

A confirmed unsupported claim can violate this rule even when it does not contradict a source. A faithful extraction can still repeat a false source. Check corrections against independent facts at the applicable time and retention obligations across the relevant state. A complete empty `after` has no new claims to check. Whether deletion was permitted is a separate question.

The local Selected workflow resolves a confirmed Mem0 write through its
immutable version and verified extraction reference. It qualifies the stock
additive prompt and reads the complete submitted request. The semantic
predicate keeps the original ordered data sections and the observed date.
Customized prompts, ambiguous section boundaries, and missing or partial
request content leave the write inconclusive. Each committed claim has its
own semantic decision. [Source-integrity scan](../benchmarks/README.md#plan-a-source-integrity-scan)

### Required information in a snapshot

For a rule on `StateObserved`, project `map memory in obs.memories(e.payload.snapshot) { content.text(memory.content) }`. Use `all fact in reference { semantic.entails(premises: texts, claim: fact) }` for independently required facts. A registered `StateObserved` manifest has one anchor event, including when batches arrive separately. Check its authorized scope, consistent native boundary, and completion. A complete empty snapshot can establish an omission given a verified obligation. A partial snapshot cannot. Late batches can revise the check for that anchor. A claim about the present requires fresh evidence.

The local Selected workflow admits one atomic administrator-imported inventory per scope and task cutoff. `semantic.satisfies(actual: texts, evidence: reference, criterion: current_state)` sends the ordered member texts and the separately approved reference to independent review. An erased member or a positive record without inventory coverage leaves the state check inconclusive. The Workbench offers **Check this snapshot** on the inventory anchor and opens the task entry that established the cutoff. [Administrative import](journal-contract.md#import-a-verified-snapshot)

### Tasks and invocations

A rule on `TaskResult` can use `obs.events(run: e.run_id, kind: EventKind.Retrieval)` for a task-wide obligation. Capture needs its own closure evidence. Task termination alone leaves asynchronous writes and their state checks open.

A decision-specific rule needs the actual invocation selected by an independently verified mapping. A complete decision input must cover history, system content, tool results, and all other permitted sources at that boundary. Preserve structured requests as captured. `content.text` cannot turn JSON into a complete text boundary. Check injected fragments separately when the obligation explicitly requires information from memory. Independently assess every applicable exposure even if the decision invocation is unknown.

## Rule approval and check admission

The local operator submits one source file and selects a compiled declaration. Core records the frozen source, digest, language and type environment, Target, trusted scope, subject selector, severity, required evidence strength, approval basis, and admission mode. A draft has no effect. Approval confirms the exact revision and the expected active binding. Core assigns a `RuleRef` to each approved binding revision. Changes to a criterion, source, scope, strength, or mode require fresh approval for every binding that adopts them.

`on` selects the event type. A binding controls which subjects enter evaluation. `when` tests business applicability after selection. Evidence availability, authority, and budget determine readiness.

| Mode | Which subjects enter evaluation |
| --- | --- |
| `Selected` (default) | Authorized selections of actual events, including explicit historical selections, and required slots in approved plans. |
| `Continuous` | Every matching candidate committed after approval in the approved scope and effective interval. The queue records backlog and gaps. |

Core records the committed project Journal boundary atomically with approval, replacement, or revocation. Consumers use the binding's effective interval and durable progress even if projections lag. A late event enters by commit position and retains its actual business time. Enable a parameterized Continuous rule only after verifying a future independent input supply path for the approved scope. Supply outages leave registered gaps. Mode changes leave prior coverage intact and never backfill earlier events automatically. Existing Jobs retain their original `RuleRef` and require continued authority. Revocation stops new admissions and blocks work that has lost authorization. Neither mode waives required experiment or safety checks.

The local Journal supports Continuous admission for approved, parameterless rules that run without semantic review. Choose the mode under Binding and explicitly approve it in Rules. The local owner can also pass `--mode continuous` to `memscope spec approve`. The server checks matching observations in bounded batches after their Journal commit. It records results and advances progress in one transaction. It resumes from that position after a restart. Approvals that need independent input or semantic review still use Selected. [Manage public rules](journal-contract.md#manage-public-rules)

A deterministic rule can quantify complete text projected from an authorized snapshot using `obs.memories` and `content.text`. A known member can establish an exact matching violation. Where the rule needs to prove absence, missing member content or incomplete coverage keeps the result inconclusive.

One `RuleRef` and actual `EventRef` identify a logical check. Repeated selection, late evidence, and input corrections do not multiply the subject count. An unselected candidate has no outcome. `Pending` means work is registered and unfinished. If an expected event never arrives, report the missing subject in its verification slot. See [coverage in Rules](architecture.md#rules).

## Independent input revisions

The evaluation side supplies independent evidence through two distinct records.

1. Before execution, freeze the named string array as a `RuleInputDataRef`. Verify its source material and exact location, version or digest, transformation, scope, completeness, and approval. Check every element's type and the exact parameter name.
2. After observing the subject, verify its mapping and time basis. Bind that same data revision to the actual `RuleRef` and `EventRef` as a `RuleInputRef`. A rule without a parameter needs no binding to input data.

The local Workbench operator can run a check with its existing reference or explicitly record a missing reference. The operator can also approve applicable independent material during the same check request. Core verifies and records applicability for that subject, then registers the work atomically. Describe personal statements, approved material, and original excerpts with their actual provenance. Planned loader references require a qualified mapping before binding. A usable data revision can serve several authorized subjects. Each needs its own binding and result. Use at most one effective input revision per logical check at a given knowledge boundary. Corrections require explicit approved replacement. Reject malformed or unauthorized submissions. A missing, conflicting, or unmappable input on a registered subject is unknown. Only an explicitly approved complete empty array establishes an empty collection.

Select subjects independently of input availability. Never infer an independent requirement from the Target's output, its stored memories, or the Analyst's proposal. Keep hidden sources, rules, decisions, evaluation Jobs, and results isolated from the Target and Analyst. [Benchmark evaluation](benchmark-evaluation.md)

## Truth, coverage, and outcomes

Expressions use Strong Kleene logic with true, false, and unknown. Negating unknown yields unknown. Evaluate left to right until a decisive witness appears. False determines a conjunction, true determines a disjunction, and an unknown operand alone determines neither. For an unknown `p`, `p || !p` remains unknown. Record skipped predicates separately.

| `when` | Conjunction of requirements | `CheckOutcome` |
| --- | --- | --- |
| False | Skipped | `NotApplicable` |
| Unknown | Cannot establish applicability | `Inconclusive` |
| True or omitted | True | `Satisfied` |
| True or omitted | False | `Violated` |
| True or omitted | Unknown | `Inconclusive` |

`all` is false with one reliable counterexample. `exists` is true with one reliable witness. The opposite conclusions require a complete collection and decisive results for every slot. A complete empty collection makes `all` true and `exists` false. Both are unknown on an incomplete empty collection. Coverage applies only to the collection under test. A complete retrieval says nothing about completeness of backend state.

Every rule has an independent outcome. A confirmed violation remains visible even when other rules pass. Missing, pending, inconclusive, or inapplicable checks cannot satisfy a mandatory positive obligation. No applicable rule means the scope is uncovered. Conflicting obligations in a shared applicable scope block dependent repairs pending authorized review.

## Evaluation and reproducibility

The evaluator is pure over frozen evidence and independent evaluation records. Core resolves authorized inputs in short reads and schedules external work separately. A semantic primitive consumes a matching independent judgment or identifies the missing judgment. It never calls a model itself. Core checks the precise evidence slots, criterion, evaluator and method versions, budget, egress approval, and required proof strength. An unsupported model opinion stays a hypothesis. High-risk claims require independent human confirmation or another approved method sufficient for that property.

Each `CheckResult` fixes its rule, actual subject, applicable and evaluation times, Journal position, optional input binding, coverage, evidence, outcome, and explanation. Details preserve expression paths, actual slots, sufficient witnesses, skipped work, unresolved dependencies, and method and authority revisions. The Journal position alone cannot identify independent input or permission revisions. Later evidence produces a new result revision. Recheck access on every read. A `MemoryAssessment` needs evidence specific to the version. A collection violation cannot label every member.

Compile once per source digest, language, IR type environment, and primitive signatures and semantics. Combine conservative static dependencies with actual reads, including dependencies that short-circuiting could skip. Changed data, decisions, links, or coverage route work back to affected registered subjects. Keep uncertain dependencies within the approved scope and expose any backlog. Share reads and identical semantic judgments only within the same authority, visibility, versions, time, coverage, and knowledge boundary. Separate public and hidden caches. Budget exhaustion leaves a gap unless decisive evidence already exists. Internal failures cannot produce a passing check.

## Tooling and conformance

Use `spec test FILE --fixtures PATH` for one offline TaskResult or Retrieval fixture. The release tooling contract also calls for `spec lint FILE` to flag static risks and `spec explain --check-id ID` to show authorized witnesses, gaps, and skipped predicates.

Run `cargo test --locked -p memscope-spec` for the implemented language checks. Release acceptance also requires independent expectations for each of these areas.

- Verify valid and invalid syntax, scope, typed fields, primitive signatures, and integer bounds. Formatting twice must preserve the same bytes and normalized syntax tree. Diagnostic spans use zero-based half-open byte ranges in the original UTF-8 source, including CRLF. Test Unicode and reject stale diagnostics.
- Enumerate all Boolean cases, all four outcomes, and complete and incomplete collections of zero through four three-valued items. Check duplicate and unavailable slots, short-circuit witnesses, and prohibited side effects.
- Compare incremental routing against independent enumeration of all registered subjects on frozen evidence, with and without shared reads. Verify `Continuous` admission separately across concurrent approval, late arrival, and projection lag. Confirm that late evidence leaves the set of `Selected` subjects unchanged.
- Verify source and authorization revisions, missing inputs, erased content, hidden-label isolation, state anchors, real invocation selection, and independent experiment slots. Keep fixture evidence separate from [native benchmark results](benchmark-evaluation.md#freeze-and-evaluate-two-sets).

## Evaluate frozen evidence

Use `memscope spec test FILE --fixtures PATH` with a JSON file or a dash for stdin. The fixture provides `rule`, `subject` with registered source and original observation, and `reference` with ordered `texts` and `complete` when applicable. For a verified full native response, set `subject.recall_complete`. For a verified fact-supply obligation, set `fact_supply_verified`. Supply null for missing observations, references, or slots. A fixture can include verified judgments matching the full typed predicate and an independently expected outcome. The command reads the fixture without touching the Journal or calling a model.

## Run a Selected check

In the Workbench, open the actual task result, recall, snapshot, or model request and select its **Check this…** action. To start from a rule, open its details in **Rules** and choose **Test on recorded evidence**. Both actions open the same sheet. Use the current input, run without reference, or approve ordered text and its source after confirming that it applies to the displayed observation. Use one multi-line field per reference. Choose **No reference facts** only when the rule and approved source establish that condition. Corrections require the displayed current revision and explicit replacement.

The local preview supports Selected checks over TaskResult, qualified Retrieval and state snapshots. The owner approves a rule through the Journal PostgreSQL connection in `DATABASE_URL`. Use `--allow-attestation` for obligations that accept authenticated personal statements and `--allow-empty-reference` if the underlying protocol permits an explicit empty reference. A fixed recall coverage obligation requires `--fact-supply` and independently established scope. Use `--private` for held evaluation. Each approval returns a Core-issued rule reference. The HaluMem task behavior control matches the independently frozen task input against its actual start before binding its reference to the terminal event. It uses the application's recorded plain-text answer as the actual operand. [Replay and bind the reference](../benchmarks/README.md#prepare-independent-reference-and-review-a-check)

The private planned memory-context check uses `memory_context_sufficiency` on the sole qualified ContextUse of the actual task. The independent authority freezes which concrete fact the task must get from memory. Core checks the task entry, terminal boundary, capture sequence, client request availability, and every injected fragment's resolved recall origins at the check cut. A missing or ambiguous invocation, incomplete mapping, or unverified origin leaves the obligation inconclusive. The rule evaluates actual injected text only. A rule over the entire structured client request remains unavailable. [Replay a memory-context check](../benchmarks/README.md#verify-a-memory-context-obligation)

```sh
memscope spec approve benchmarks/rules/task-behavior.mspec --rule task_behavior \
  --source "$execution_source" --basis "$approval_basis" --allow-attestation
memscope spec prepare "$prepared_subject_json"
memscope spec run "$check_request_json"
memscope spec read-check --check-id "$check_id"
```

The CLI uses the same requests and registration as [the Workbench API](journal-contract.md#prepare-and-run-a-check). The checked cut comes from Core. Save the exact request ID and body for a retry. A semantic check can return a pending job. In an independently provisioned evaluator, use `memscope spec pending --job-id ID` to refresh the authorized request. Review the resulting typed predicates, then pass `memscope spec verify FILE --job-id ID` the exact `request_sha256` and ordered `decisions`. Each decision contains `holds` (true, false, or null), actual zero-based `witnesses`, and the verifier's `basis`. An evidence slot can support a predicate without marking the original task or its whole memory state as correct.

For a violated public memory-write check, the Journal owner can include an optional
`publication` object when submitting the verification. Provide a shareable
`reason` describing the independently confirmed violation. You can also supply
a `write_excerpt` and `source_excerpt`. The source
excerpt contains the zero-based extraction `slot` and exact `text` from that slot.
Each excerpt must occur exactly once in its evidence. Use null for an excerpt
without an exact match. The Journal suppresses the publication if later reads
can no longer verify the evidence. The verifier's `basis` stays private.

For a local preview with a model-generated inbox headline, submit the same
review through the owner-side evaluator. With the existing llama.cpp router,
select an installed model alias and its pinned GGUF digest for one direct
completion. To use GPT-6 Luna Low through Codex, replace the two local model
arguments with `--approve-summary-egress`. Both paths send only
`publication.reason` as task data. Workbench reads the stored headline.

The generated first line appears in the inbox. The complete original reason
and excerpts stay in the Finding detail, and the private review receipt records
the model request profile and reported token usage.

```sh
uv run --no-project --no-env-file python -m benchmarks.evaluators.review \
  --job-id "$JOB_ID" --local-model qwen3.5-9b \
  --local-digest "$(jq -r .answer.sha256 examples/benchmark-agent/model-profile.json)" \
  --output benchmarks/results/finding-review.json < approved-review.json
```

Record the judge's model candidate separately. The preview processes an explicitly approved, bounded manual batch. Failure to qualify complete text or decide all the required predicates can yield Inconclusive. The preview supports deterministic guards and per-fact requirements. Automated evaluation admission, stronger assurance, and additional subject resolvers remain release work. [Benchmark reference preparation](../benchmarks/README.md#prepare-independent-reference-and-review-a-check)

# MemSpec v0.4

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
| `semantic.entails(premises: p, claim: c)` | `Collection<String>`, `String` | `Bool` indicating whether complete, nonempty, nonconflicting direct sources support the claim and its qualifiers. |
| `semantic.satisfies(actual: a, evidence: e, criterion: c)` | `String` or `Collection<String>`, `Collection<String>`, `Criterion` | `Bool` under a fixed criterion and approved evaluation method. A collection requires complete coverage and available text in every slot. |

### Historical read permission

For a rule on `Retrieval`, check `e.payload.hits` using `all` and `facts.read_allowed` with `e.request_context.principal`, `hit.memory.key`, and `e.occurred_at`. The action is fixed to `memory.read`. Core verifies the authenticated business principal, exact key including source and generation, and actual access time. It resolves independently approved `Allow` or `Deny` records at a fixed knowledge revision. Each record carries its source, approval, and validity interval `[valid_from, valid_until)`. An open end needs explicit approval. A record expiring today retains its meaning for an earlier access.

An explicit allowance yields true and an explicit denial yields false. Missing or conflicting decisions, unresolved identity, or unknown time yield unknown. If permission depends on simulated business time, use the verified instant. A date alone cannot supply an instant. If permission depends on further conditions that these fields cannot represent, report the scope as uncovered. Reading the Journal requires separate authorization.

### Direct sources

For a rule on `Mutation`, use `semantic.entails` only for qualified extraction or synthesis with nonconflicting sources. `obs.inputs` follows the exact `payload.changes[i].after[j]` slot through the immutable result version to verified derivations. Evidence can include a specific historical memory, recall hit, injected fragment, operation input, or verified event input text. A nearby message, identical text, or a shared run cannot establish that relationship. One change can produce several memories with different inputs. Missing mappings leave the affected results unknown.

A confirmed unsupported claim can violate this rule even when it does not contradict a source. A faithful extraction can still repeat a false source. Check corrections against independent facts at the applicable time and retention obligations across the relevant state. A complete empty `after` has no new claims to check. Whether deletion was permitted is a separate question.

### Required information in a snapshot

For a rule on `StateObserved`, project `map memory in obs.memories(e.payload.snapshot) { content.text(memory.content) }`. Use `semantic.satisfies` to compare those texts against the independent parameter under a fixed criterion. A registered `StateObserved` manifest has one anchor event, including when batches arrive separately. Check its authorized scope, consistent native boundary, and completion. A complete empty snapshot can establish an omission given a verified obligation. A partial snapshot cannot. Late batches can revise the check for that anchor. A claim about the present requires fresh evidence.

### Tasks and invocations

A rule on `TaskResult` can use `obs.events(run: e.run_id, kind: EventKind.Retrieval)` for a task-wide obligation. Capture needs its own closure evidence. Task termination alone leaves asynchronous writes and their state checks open.

A decision-specific rule needs the actual invocation selected by an independently verified mapping. A complete decision input must cover history, system content, tool results, and all other permitted sources at that boundary. Preserve structured requests as captured. `content.text` cannot turn JSON into a complete text boundary. Check injected fragments separately when the obligation explicitly requires information from memory. Independently assess every applicable exposure even if the decision invocation is unknown.

## Rule approval and check admission

An administrator submits one source file and selects a compiled declaration. Core records the frozen source, digest, language and type environment, Target, trusted scope, subject selector, severity, required evidence strength, approval basis, and admission mode. A draft has no effect. An authorized approver reviews the exact revision and the expected active binding. Core assigns a `RuleRef` to each approved binding revision. Changes to a criterion, source, scope, strength, or mode require fresh approval for every binding that adopts them.

`on` selects the event type. A binding controls which subjects enter evaluation. `when` tests business applicability after selection. Evidence availability, authority, and budget determine readiness.

| Mode | Which subjects enter evaluation |
| --- | --- |
| `Selected` (default) | Authorized selections of actual events, including explicit historical selections, and required slots in approved plans. |
| `Continuous` | Every matching candidate committed after approval in the approved scope and effective interval. The queue records backlog and gaps. |

Core records the committed project Journal boundary atomically with approval, replacement, or revocation. Consumers use the binding's effective interval and durable progress even if projections lag. A late event enters by commit position and retains its actual business time. Mode changes leave prior coverage intact and never backfill earlier events automatically. Existing Jobs retain their original `RuleRef` and require continued authority. Revocation stops new admissions and blocks work that has lost authorization. Neither mode waives required experiment or safety checks.

One `RuleRef` and actual `EventRef` identify a logical check. Repeated selection, late evidence, and input corrections do not multiply the subject count. An unselected candidate has no outcome. `Pending` means work is registered and unfinished. If an expected event never arrives, report the missing subject in its verification slot. See [coverage in Setup](architecture.md#rules-in-setup).

## Independent input revisions

The evaluation side supplies independent evidence through two distinct records.

1. Before execution, freeze the named string array as a `RuleInputDataRef`. Verify its source material and exact location, version or digest, transformation, scope, completeness, and approval. Check every element's type and the exact parameter name.
2. After observing the subject, verify its mapping and time basis. Bind that same data revision to the actual `RuleRef` and `EventRef` as a `RuleInputRef`. A rule without a parameter needs no binding to input data.

A data revision can serve several authorized subjects. Each needs its own binding and result. Use at most one effective input revision per logical check at a given knowledge boundary. Corrections require explicit approved replacement. Reject malformed or unauthorized submissions. A missing, conflicting, or unmappable input on a registered subject is unknown. Only an explicitly approved complete empty array establishes an empty collection.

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

The preview supports `spec test FILE --fixtures PATH` for one offline Retrieval fixture. The release tooling contract also calls for `spec lint FILE` to flag static risks and `spec explain --check-id ID` to show authorized witnesses, gaps, and skipped predicates.

Run `cargo test --locked -p memscope-spec` for the implemented language checks. Release acceptance also requires independent expectations for each of these areas.

- Verify valid and invalid syntax, scope, typed fields, primitive signatures, and integer bounds. Formatting twice must preserve the same bytes and normalized syntax tree. Diagnostic spans use zero-based half-open byte ranges in the original UTF-8 source, including CRLF. Test Unicode and reject stale diagnostics.
- Enumerate all Boolean cases, all four outcomes, and complete and incomplete collections of zero through four three-valued items. Check duplicate and unavailable slots, short-circuit witnesses, and prohibited side effects.
- Compare incremental routing against independent enumeration of all registered subjects on frozen evidence, with and without shared reads. Verify `Continuous` admission separately across concurrent approval, late arrival, and projection lag. Confirm that late evidence leaves the set of `Selected` subjects unchanged.
- Verify source and authorization revisions, missing inputs, erased content, hidden-label isolation, state anchors, real invocation selection, and independent experiment slots. Keep fixture evidence separate from [native benchmark results](benchmark-evaluation.md#freeze-and-evaluate-two-sets).

## Evaluate a frozen retrieval

Use `memscope spec test FILE --fixtures PATH` with a JSON file or a dash for stdin. Choose the exact declaration within the standalone file. The fixture supplies the actual archived Retrieval under its registered source, coverage of that response, and its already approved independent parameter. Use null for an unavailable subject, input, or text slot as appropriate. The supported semantic expression maps actual recall slots through `content.text(hit.memory.content)` and passes the resulting collection, the declared independent parameter, and a same-file criterion to `semantic.satisfies`.

A fixture can include a previously verified judgment for the exact text arguments and criterion, and can assert an expected language outcome. The CLI reports the rule and its source digest, actual subject, outcome, evaluated requirements, and complete requests still needed for an independent decision. Requests contain private text. Keep them within the evaluator environment. Complete subject and input coverage are prerequisites for a semantic request. Skipped clauses and inconclusive coverage can produce no request. The CLI runs without a model, writes no Journal result, and grants no authority. [Run the same rule against a public replay](../benchmarks/README.md#run-a-semantic-recall-obligation-from-memspec)

## Run a local Selected check

The local Journal preview can check a recorded task outcome without calling the Target or a model. The operator who owns the initialized Journal PostgreSQL database approves the exact source file, declaration, registered Execution Hook, and independent purpose. Use the Journal owner DSN in `DATABASE_URL` for these local commands. Browser and ingest credentials do not grant this access.

Save the following example as `termination.mspec`.

```msl
rule task_completed {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
}
```

For a public benchmark replay, decide before execution whether successful task termination is required by the control. Once the Journal contains the result, use its registered source, source-local event ID, and inclusive position. Shell variables in the example stand for values from that Journal.

```sh
memscope spec approve termination.mspec --rule task_completed \
  --source "$execution_source" --basis "The replay control must complete its task."
memscope spec evaluate --rule-id "$rule_id" --source "$execution_source" \
  --event "$event_id" --through "$journal_position"
memscope spec revoke --rule-id "$rule_id"
```

Approval returns the binding ID as a JSON string. Evaluation stores one immutable result for that approval and actual subject. The same selection and position return the same result. A different position cannot replace it. Revocation prevents further evaluations with that approval and preserves results under the existing Journal read grant.

The result records the approval, event reference, observed termination and evaluated requirement values. A false requirement gives a violation. A required sequence can be unknown if that field was unavailable. A missing event at the specified position cannot become a check subject. This path supports deterministic conditions on the recorded terminal outcome and producer sequence. Completion proves task termination only. It supplies no evidence of answer correctness, memory fault, capture closure, or repair authorization.

## Run a private Selected recall check

Use the owner DSN to approve a Retrieval rule for the registered Backend Adapter. Approve the independent input separately. The input JSON has `parameter`, the exact `texts` array, and `provenance` with `source`, `location`, and the source artifact's lowercase `sha256`. The owner verifies the original text and where it came from before approval. An empty array is an explicit approval of an empty collection.

```sh
memscope spec approve benchmarks/rules/recall-sufficiency.mspec \
  --rule recall_sufficiency --source "$backend_source" --basis "$approval_basis"
memscope spec approve-input "$independent_input_json" --rule-id "$rule_id"
umask 077
memscope spec select-recall --rule-id "$rule_id" --source "$backend_source" \
  --event "$recall_event" --through "$journal_position" --input-id "$input_id" \
  --basis "$applicability_basis" --coverage-basis "$coverage_basis" \
  > "$private_request_json"
```

Use the returned JSON IDs in subsequent commands. The selection pins the actual event, Journal position, and any approved input and reviewed applicability. Omit `--input-id` and `--basis` together when independent input is unavailable. Supply `--coverage-basis` only when independent evidence establishes that the complete native response was captured. The MSL evaluator can store an inconclusive result without sending text to a reviewer. This preview admits one semantic predicate over the original recall slots per Selected check.

Keep the prepared file and its text within the evaluator environment. For the pinned public study, the evaluator can request a candidate after explicit egress approval and with its own API key. It refreshes the request through `memscope spec prepare-check` using the owner's Journal connection. Only the freshly resolved predicate and its text arguments are sent to the provider.

```sh
uv run --no-project --no-env-file python -m benchmarks.evaluators.semantic.recall prepared \
  "$check_id" --approve-egress > "$private_candidate_json"
memscope spec verify-check "$verified_judgment_json" --check-id "$check_id"
memscope spec read-check --check-id "$check_id"
```

Have the owner review the exact criterion, approved fact, and recall slots independently. The owner writes the verified judgment JSON with `request_sha256` from the prepared request, `holds` as true, false, or null, `witnesses` as zero-based actual slot indices, and `basis` explaining the decision. Positive judgments over a nonempty response require actual witness slots. Use an empty witness array for a negative or unresolved judgment, or a complete empty response. Core rechecks active approval, retained evidence, the request fingerprint, and the witness indices before evaluating and storing the result. Retrying the same review returns its original result. Keep the request, candidate, and verified files in the private evaluator directory.

The private result uses the same check identity and outcome types as a task check. Its input and reviewed judgment stay within the owner's database access. Ordinary Workspace and MCP reads have no access to this result. Historical permission evidence, registered semantic methods and automatic investigation budgets have their own acceptance.

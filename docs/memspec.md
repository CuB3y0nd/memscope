# MemSpec v0.3

MemSpec is the executable specification for independent checks on recorded memory behavior. This page specifies the target implementation. [Development status](development.md) tracks verified capabilities.

## Authority and lifecycle

A project administrator registers approved modules, schemas, fact tables and explicit rule bindings in `memscope.toml`. A binding fixes the Target, authorized scope, subject and applicable event kinds, and a boundary of `event`, `task_end` or `checkpoint`. Event evaluation reads the actual committed boundary. Task evaluation uses a recorded terminal boundary and its coverage. Checkpoint evaluation uses a preregistered actual event slot or the anchor of a qualified StateObserved snapshot. State checks require the real snapshot and its applicable scope and coverage. Fact revisions and deadlines can schedule fresh checks while preserving prior results.

Rules consume typed views of actual Memory IR. Registered schemas validate permitted observed content. Versioned fact tables supply independent authorized truth with provenance and effective intervals. Keep original labels on the independent evaluation side. Separate business reference time, native and observation clocks, independent validity, and Journal knowledge. Registered module imports expose directly declared approved named criteria only. Imports never activate a rule or create bindings.

Fix the approved subject binding independently of fact availability. Evaluate every applicable observed disclosure. A necessary-information check for a decision must select its actual authorized invocation within the observed task. If that invocation or its full relevant client context cannot be established, record an inconclusive slot. A separate confirmed violation on another invocation remains visible. An application result may combine any number of calls and tool results. For structured client requests, use `content.decode` with the registered request schema to read the fields that carry actual information.

A `CheckResult` freezes its approved rule and binding revisions, subject, applicable time, Journal boundary, fact revisions, coverage and permitted evidence. Evaluation details identify expression paths, actual slots and sufficient witnesses. A `MemoryAssessment` is an authorized per-version view of relevant checks. Keep conflicts and pending reevaluation visible. A semantic assessment and a native current record answer different questions.

## Canonical grammar

```ebnf
File        = { Import } { Criterion | Rule } EOF ;
Import      = "import" Ident ";" ;
Criterion   = "criterion" Ident "=" String ";" ;
Rule        = "rule" Ident "{" "on" Ident "as" Ident ";"
              { Let } [ When { Let } ] Require { Require } "}" ;
Let         = "let" Ident "=" Expr ";" ;
When        = "when" Expr ";" ;
Require     = "require" Expr ";" ;
Expr        = Or ;
Or          = And { "||" And } ;
And         = Equality { "&&" Equality } ;
Equality    = Order [ ("==" | "!=") Order ] ;
Order       = Sum [ ("<" | "<=" | ">" | ">=") Sum ] ;
Sum         = Unary { ("+" | "-") Unary } ;
Unary       = ("!" | "-") Unary | Postfix ;
Postfix     = Primary { "." FieldName | "[" String "]" } ;
Primary     = Literal | Call | Ident | Record | Quantifier | Projection | "(" Expr ")" ;
Call        = Ident { "." Ident } "(" [ Arg { "," Arg } [ "," ] ] ")" ;
Arg         = FieldName ":" Expr ;
Record      = "{" [ Arg { "," Arg } [ "," ] ] "}" ;
Quantifier  = ("all" | "exists") Ident "in" Expr "{" Expr "}" ;
Projection  = "map" Ident "in" Expr "{" Expr "}" ;
Literal     = String | Integer | Decimal | "true" | "false" | "null" ;
FieldName   = ASCII identifier spelling, including reserved words ;
```

Source is UTF-8 with case-sensitive ASCII identifiers, JSON string escapes, finite decimals and `//` line comments. Integer literals contain unsigned decimal digits and use unary negation for negative values. Decimal literals require digits on both sides of the decimal point. The grammar excludes scientific notation and chained comparisons. Call arguments are named, unique, and statically checked. Reserved spellings can be fields in a field position. Fields, record keys, calls, event kinds and direct imported criterion references resolve statically. Local names cannot shadow an existing declaration, reserved namespace, or registered enum. References to local declarations follow their definitions. A lazy let is resolved once when needed. The optional when gates applicability. Requirements are Boolean and conjoined. Types have no implicit coercions. Decimal values use the specified precision of 18 and at most nine fractional digits. Use JSON strings at the shared wire boundary. Checked overflow and failed decoding have typed failure reasons.

Numeric and ordered comparison stays within type. Int and UInt use checked 64-bit integer operations. Decimal addition and subtraction are exact within the declared range and overflow becomes unknown. Float preserves finite native values for same-type comparisons. Timestamp and Duration carry typed order. Compare verified references by identity and return unknown when the native generation cannot be resolved. Absent values in ordinary comparisons are unknown. Check absence with the explicit primitive.

## Truth and coverage

Values distinguish known, proven absent, and unknown. Explicit JSON null is known if its schema allows it. Strong Kleene conjunction and disjunction preserve decisive witnesses. False applicability gives `NotApplicable` and unknown applicability gives `Inconclusive`. Applicable requirements produce `Satisfied`, `Violated` or `Inconclusive`.

Check required bindings independently. A confirmed violation takes precedence. A pending, unexamined, or unsupported required slot prevents a passing verdict. An uncovered scope has no applicable verified requirement. Preserve short-circuit witnesses and identify skipped expressions.

Use one of the nine actual ObservationEvent variants as the rule subject. A missing required event produces a missing subject or inconclusive evaluation against its declared slot. A recorded task result can fix the response boundary while leaving asynchronous writeback and later state checks pending. Aggregate multi-task verification over the actual planned slots in Core.

A complete empty collection makes `all` true and `exists` false. A known false item can disprove `all` on a partial collection, and a known true item can prove `exists`. Missing witnesses on partial evidence stay unknown. `map` preserves identity, order, coverage and unknown slots.

## Closed set of built-ins

| Primitive | Named parameters and purpose |
| --- | --- |
| `content.text` | value. Read complete authorized UTF-8 text. |
| `content.decode` | value, schema. Validate actual JSON against a registered schema. |
| `facts.at` | table, key, time. Resolve independent facts at the precise timestamp specified by that table's contract and the evaluation's fixed Journal boundary. |
| `obs.events` | run, kind. Read a typed recorded event collection for the actual run. |
| `memory.ref` | observation. Resolve a verified immutable version. |
| `obs.derivation_inputs` | change, result. Read inputs through recorded native derivation evidence. |
| `semantic.entails` | premises, claim. Evaluate whether actual sources support a claim. |
| `semantic.satisfies` | actual, evidence, criterion. Judge actual text by an approved criterion. |
| `obs.memory_state` | snapshot. Read recorded observations and coverage from a registered snapshot. |
| `is_absent` | value. Test proven absence with uncertainty preserved. |
| `count` | items. Count a proven complete collection. |

Semantic calls use a separate authorized evaluator identity with approved criteria, versioned models and cache, and independent quotas, time and spend limits. For a high-risk business or security claim, require independently authorized human confirmation or a sufficient-evidence method approved for that property. Report unknown when that threshold is unmet. An LLM judgment alone cannot authorize native application. Protect hidden criteria and labels in output, errors, logs, timing and caches. Missing, erased or forbidden content can prevent a decision.

Use a verified operation instant for a rule tied to the actual access time. A rule about a simulated business time needs the qualified instant actually used by the Target or another independently approved exact time. Return unknown if a precise instant is required and the evidence only supplies a date. Date-grain assertions may use an explicitly registered business date key or an approved run or snapshot binding at the proper cutoff. A task transport's request ID can correlate execution evidence. Derivation from native inputs requires a specific text slot or verified source relation.

## Compiler and tooling

Compile approved source into typed IR with expression paths and conservative routing dependencies. Cache by source, dependencies, schemas, bindings and engine revisions as applicable. Real committed events, fact revisions, deadlines and registered checkpoints can trigger bounded reevaluation. Incremental routing must agree with full evaluation under equivalent inputs. Deterministic checks have their own bounded queue.

Keep the evaluator pure over frozen inputs and independently approved semantic records. Core mediates evidence loads, permissions, scheduling, and external evaluation. Hold short database reads at a fixed knowledge boundary and recheck current permissions across calls. A rule execution never holds a database transaction open waiting for a model. New evidence leads to a new result revision. Reuse semantic results only for the same authorized evidence, method, criteria and version.

Use `memscope spec fmt rules/` to format regular `.mspec` files and `memscope spec fmt --check rules/` to report differences without writing files. The command accepts files or directories, reports syntax errors with source positions, and validates inputs before writing. The formatter preserves comments, string escapes, and declaration order. It accepts up to 256 KiB of UTF-8 source and bounds nested expressions.

The Rust crate `memscope-spec` can compile and evaluate a task termination rule on a selected observation. The caller supplies the observation and its registered source ID from the same authorized Journal row. The evaluator returns the rule outcome, that reference, and the number of requirements evaluated in order.

```memspec
rule task_finishes {
    on TaskResult as event;

    when event.payload.outcome != TaskOutcome.Cancelled;

    require event.payload.outcome == TaskOutcome.Completed;
}
```

This rule tests an independently declared expectation about task termination. It says nothing about the answer's correctness or the completeness of capture. A missing task result is `Inconclusive`. An observed cancellation makes this rule `NotApplicable`. The compiler supports the `TaskResult` subject, `payload.outcome`, the three `TaskOutcome` members, Boolean literals and operators, and exact same-type equality and inequality. It produces a positioned error for unsupported constructs. Runtime binding approval, additional evidence fields, and evaluation from a registered Journal rule are planned. Run `cargo test --locked -p memscope-spec` to verify the compiler and evaluator.

Save the rule above in `rules/termination.mspec` and put the following
`memscope.toml` in its project directory.

```toml
language_version = 1

[modules.termination]
file = "rules/termination.mspec"

[rules.task_completion]
module = "termination"
rule = "task_finishes"
evaluate_at = "event"
revision = 1
target = "reference-target"
severity = "high"
source = "task-termination-contract"
```

Run `memscope spec check --manifest memscope.toml` to typecheck all declared
modules and resolve each explicit binding to the named rule in its selected
module. It reports the numbers of modules, bindings, schemas, and fact tables
checked. It reads at most 64 KiB for the manifest and 256 KiB per module or
schema. Each source path must be project-relative and resolve inside the
project. Each canonical source file can have one declared name of its kind.
Multiple bindings or tables can reference that name. The executable rules
currently cover task outcomes. Imports remain pending. Run
`cargo test --locked -p memscope-cli --test cli manifests` to verify the
command.

Add a table declaration and its value schema to the same manifest.

```toml
[schemas.memory_expectation]
file = "schemas/memory-expectation.json"

[facts.memory_expectation]
key = { snapshot = "SnapshotRef" }
schema = "memory_expectation"
source = "approved-independent-evaluation"
```

```json
{
  "type": "object",
  "properties": {
    "required": {"type": "array", "items": {"type": "string"}}
  },
  "required": ["required"],
  "additionalProperties": false
}
```

The schema checker accepts closed objects with declared properties, arrays of
one item type, strings, Booleans, signed 64-bit integers, and decimals with
up to 18 digits of precision and nine fractional digits. Use an array of
exactly one supported type and `"null"` for a nullable value. A scalar enum
must contain at least one literal and each literal must match the declared
type. References, alternative schemas, duplicate keys, and executable
extensions are rejected.

A fact key names at least one field and specifies each field's type. The
checker recognizes `String`, `Bool`, `Int`, `Decimal`, `Timestamp`,
`SnapshotRef`, `RunId`, `InvocationId`, `PrincipalRef`, and `MemoryKey`.
The optional `x-memspec-type` annotation checks the JSON base type of
registered domain types and the required outer fields of `PrincipalRef`
and `MemoryKey`. Enumerated memory generations must use canonical decimal
strings. The CLI checks the declaration. Native key variants and typed
identities must be checked against the protocol and actual evidence when
facts are imported.
Approving a source, importing rows, and selecting a deployment scope require
separate Core operations.

Lint, offline rule tests, evidence explanation, and facts import belong to the planned compiler workflow. Run the design Appendix A.12 and A.16 corpus for grammar and types, truth and collections, evidence and isolation, facts, routing, checkpoints, experiments and late evidence. Publish incremental/full evaluation and matched-budget Analyst comparisons on frozen evidence.

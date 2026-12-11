# MemSpec v0.3

MemSpec is the executable specification for independent checks on recorded memory behavior. This page specifies the target implementation. [Development status](development.md) tracks verified capabilities.

## Authority and lifecycle

A project administrator registers approved modules, schemas, fact tables and explicit rule bindings in `memscope.toml`. A binding fixes the Target, authorized scope, subject and applicable event kinds, and a boundary of `event`, `task_end` or `checkpoint`. Event evaluation reads the actual committed boundary. Task evaluation uses a recorded terminal boundary and its coverage. Checkpoint evaluation uses a preregistered actual event slot or the anchor of a qualified StateObserved snapshot. State checks require the real snapshot and its applicable scope and coverage. Fact revisions and deadlines can schedule fresh checks while preserving prior results.

Rules consume typed views of actual Memory IR. Registered schemas validate permitted observed content. Versioned fact tables supply independent authorized truth with provenance and effective intervals. Keep original labels on the independent evaluation side. Observation time, backend time, business effective time and Journal knowledge remain distinct. Registered module imports expose directly declared approved named criteria only. Imports never activate a rule or create bindings.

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

Source is UTF-8 with case-sensitive ASCII identifiers, JSON string escapes, finite decimals and line comments. Call arguments are named and statically checked. Reserved spellings can be fields in a field position. Fields, record keys, calls, event kinds and direct imported criterion references resolve statically. A lazy let is resolved once when needed. The optional when gates applicability. Requirements are Boolean and conjoined. Types have no implicit coercions. Decimal values use the specified precision of 18 and at most nine fractional digits. Use JSON strings at the shared wire boundary. Checked overflow and failed decoding have typed failure reasons.

Numeric and ordered comparison stays within type. Int and UInt use checked 64-bit integer operations. Decimal addition and subtraction are exact within the declared range and overflow becomes unknown. Float preserves finite native values for same-type comparisons. Timestamp and Duration carry typed order. Compare verified references by identity and return unknown when the native generation cannot be resolved. Absent values in ordinary comparisons are unknown. Check absence with the explicit primitive.

## Truth and coverage

Values distinguish known, proven absent, and unknown. Explicit JSON null is known if its schema allows it. Strong Kleene conjunction and disjunction preserve decisive witnesses. False applicability gives `NotApplicable` and unknown applicability gives `Inconclusive`. Applicable requirements produce `Satisfied`, `Violated` or `Inconclusive`.

Check required bindings independently. A confirmed violation takes precedence. A pending, unexamined, or unsupported required slot prevents a passing verdict. An uncovered scope has no applicable verified requirement. Preserve short-circuit witnesses and identify skipped expressions.

A complete empty collection makes `all` true and `exists` false. A known false item can disprove `all` on a partial collection, and a known true item can prove `exists`. Missing witnesses on partial evidence stay unknown. `map` preserves identity, order, coverage and unknown slots.

## Closed set of built-ins

| Primitive | Named parameters and purpose |
| --- | --- |
| `content.text` | value. Read complete authorized UTF-8 text. |
| `content.decode` | value, schema. Validate actual JSON against a registered schema. |
| `facts.at` | table, key, time. Resolve independent facts effective at the requested time. |
| `obs.events` | run, kind. Read a typed recorded event collection for the actual run. |
| `memory.ref` | observation. Resolve a verified immutable version. |
| `obs.derivation_inputs` | change, result. Read inputs through recorded native derivation evidence. |
| `semantic.entails` | premises, claim. Evaluate whether actual sources support a claim. |
| `semantic.satisfies` | actual, evidence, criterion. Judge actual text by an approved criterion. |
| `obs.memory_state` | snapshot. Read recorded observations and coverage from a registered snapshot. |
| `is_absent` | value. Test proven absence with uncertainty preserved. |
| `count` | items. Count a proven complete collection. |

Semantic calls use a separate authorized evaluator identity with approved criteria, versioned models and cache, and independent quotas, time and spend limits. For a high-risk business or security claim, require independently authorized human confirmation or a sufficient-evidence method approved for that property. Report unknown when that threshold is unmet. An LLM judgment alone cannot authorize native application. Protect hidden criteria and labels in output, errors, logs, timing and caches. Missing, erased or forbidden content can prevent a decision.

## Compiler and tooling

Compile approved source into typed IR with expression paths and conservative routing dependencies. Cache by source, dependencies, schemas, bindings and engine revisions as applicable. Real committed events, fact revisions, deadlines and registered checkpoints can trigger bounded reevaluation. Incremental routing must agree with full evaluation under equivalent inputs. Deterministic checks have their own bounded queue.

Keep the evaluator pure over frozen inputs and independently approved semantic records. Core mediates evidence loads, permissions, scheduling, and external evaluation. Hold short database reads at a fixed knowledge boundary and recheck current permissions across calls. A rule execution never holds a database transaction open waiting for a model. New evidence leads to a new result revision. Reuse semantic results only for the same authorized evidence, method, criteria and version.

The planned commands are `memscope spec fmt|check|lint|test|explain` and `memscope facts import`. Use typed diagnostics, format idempotently with comments and declaration order preserved, and keep explain within the caller's evidence visibility. Run the design Appendix A.12 and A.16 corpus for grammar and types, truth and collections, evidence and isolation, facts, routing, checkpoints, experiments and late evidence. Publish incremental/full evaluation and matched-budget Analyst comparisons on frozen evidence.

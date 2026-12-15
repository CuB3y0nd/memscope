# Test whether observed memory changes can drive a repair

On this experimental branch, test source fidelity directly on a confirmed native change and its actual inputs, without authoring, compiling or invoking MemSpec. First establish that a native edit can recover behavior while preserving useful information. A screening model may raise a concern with citations, an independent reviewer may confirm distortion, and only an isolated comparison can establish a behavioral effect under the tested conditions.

## Consequences

This experiment replaces the language requirement in [ADR 0006](0006-adopt-memspec-for-independent-checks.md) for the experimental path. The existing implementation on `master` is the comparison baseline. Remove its dependencies from the prototype as each path is replaced. Do not introduce a second rule language, a compatibility adapter, or a fallback to the baseline.

Keep the [observation](0001-observe-at-target-boundaries.md), [history](0002-store-immutable-observed-history.md), [isolation and approval](0003-isolate-experiments-and-authorize-native-repair.md), [shared authority](0004-share-core-across-transports.md), and [evaluation](0005-keep-target-rules-out-of-core.md) boundaries. A model citation cannot establish native lineage or grant access. A successful development comparison cannot authorize application. See the [experiment design](../memory-debugging.md) for the decisions and rejection criteria.

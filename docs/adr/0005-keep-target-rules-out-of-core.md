# Keep benchmark inputs and hidden evaluation separate

Published datasets can put histories, tasks, reference answers, and evidence labels in one file. Prepare each task and its allowed history prefix in a trusted process. Supply only permitted inputs and opaque execution identities to the Reference Target. Keep raw files, source mappings, and hidden labels outside the Target and Analyst. Load historical cases through the shared Target entry. Preserve feedback only within the approved interactive workload and isolated arm.

Development case annotations refer to actual executions and independent verification. External trace labels apply to the imported original traces. Fresh native runs establish their own identities and evidence. Benchmark annotations and loaders remain development and evaluation inputs.

The former per-checker decision is superseded by executable MemSpec bindings evaluated in Core. Keep Target-specific expectations and facts in approved rule and fact artifacts outside Core code. Captured task output remains in the Target's structure. [MemSpec ADR](0006-adopt-memspec-for-independent-checks.md) · [Benchmark evidence policy](../benchmark-evaluation.md)

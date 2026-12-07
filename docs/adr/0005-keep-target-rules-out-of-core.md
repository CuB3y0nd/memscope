# Keep Target rules outside Core

Published benchmark datasets often ship histories, questions, reference answers, and evidence labels in one file. Normalize each task and its permitted history prefix in a trusted process, then mount that prepared input in the Reference Target using opaque execution identities. Keep raw files, source mappings, and labels outside Target and Analyst access. LongMemEval and LoCoMo share the same reference executable and Mem0 integration.

Keep evidence resolution, authorization, registered checker execution, Coverage, and immutable Check Results in Core. Register independently sourced facts and deterministic assertions through the Memory Specification. Use the same Check Result contract across integrations and transports.

Keep captured task output as a structured object supplied by the Target. The workbench displays the recorded fields. A registered checker supplies an independent evaluation when its required facts and coverage are available. Update capture and readers together under the development v1 contract. [ADR 0004](0004-share-core-across-transports.md)

Natural-language evaluation records its method, version, and uncertainty. A deterministic `task_assertion` requires a registered assertion with an independently decidable outcome. Use imported trace annotations only to evaluate the original executions. The normal observation path uses fresh native operation evidence. [Benchmark inputs](../../benchmarks/README.md)

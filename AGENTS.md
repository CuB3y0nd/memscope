# Agent instructions

Read and follow [CONTRIBUTING.md](CONTRIBUTING.md) before changing the repository.

## Project constraints

- **MVP scope.** Select cases for a defined memory behavior. Confirm faults from actual observations and approved registered checks. Keep check approval, independent inputs, and historical read permissions outside the Target. Use the [benchmark evidence policy](docs/benchmark-evaluation.md) for case selection, fault attribution, and evaluation.
- **Scenario development.** Author active cases using the [local scenario format](benchmarks/README.md#author-a-scenario). REPLAY and restored experiments use the same [Benchmark Agent entry point](examples/benchmark-agent/run.py). Keep independent grading inputs outside the scenario.
- **Production observation.** Capture evidence at existing Target operation boundaries. Preserve native call counts, arguments, results, and exceptions. Queue evidence without waiting for ingestion or analysis. Serve debug queries from the Journal and its indexes.
- **Experiments and repair.** Run approved workloads and validate native repairs on independent copies from one verified cold baseline. For the MVP, apply patches only to independently authorized, quiescent demo instances after checking native preconditions.
- **Evidence.** Use immutable references for historical observations. Distinguish observed facts, independent check results, and Analyst hypotheses. Mark insufficient evidence as inconclusive.
- **Memory IR and Journal.** Review and refine the evidence model as real cases reveal recurring patterns across the [four memory problem families](docs/architecture.md#diagnose-with-independent-evidence). Resolve verifiable claims in Core using recorded facts and applicable requirements. Use semantic analysis for unresolved questions of meaning, with the smallest sufficient evidence set.
- **Shared contracts.** Follow the [protocol and transport ADR](docs/adr/0004-share-core-across-transports.md) when changing shared types, authorization, or a transport.

## Task references

- Follow [delivery and acceptance](docs/agents/delivery.md) for each implementation slice.
- Check the [roadmap](docs/roadmap.md) for MVP scope and the [architecture](docs/architecture.md) for system boundaries.
- Check [development status](docs/development.md) for verified capabilities and the [Journal contract](docs/journal-contract.md) for the current API.
- Follow the [issue workflow](docs/agents/issue-tracker.md) and [triage labels](docs/agents/triage-labels.md) for GitHub issues.
- Follow the [domain guidance](docs/agents/domain.md) for terminology and design decisions.

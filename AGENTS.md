# Agent instructions

## Project constraints

- **Production observation.** Capture evidence at existing Target operation boundaries. Preserve native call counts, arguments, results, and exceptions. Queue evidence without waiting for ingestion or analysis. Serve debug queries from the Journal and its indexes.
- **Experiments and repair.** Run active probes and validate repairs on isolated Target copies. For the MVP, apply patches only to independently authorized, quiescent demo instances after checking native preconditions.
- **Evidence.** Use immutable references for historical observations. Distinguish observed facts, independent check results, and Analyst hypotheses. Mark insufficient evidence as inconclusive.
- **Shared contracts.** Follow the [protocol and transport ADR](docs/adr/0004-share-core-across-transports.md) when changing shared types, authorization, or a transport.

## Task references

- Use the [contribution guide](CONTRIBUTING.md) for crate conventions, checks, and commits.
- Follow the [issue workflow](docs/agents/issue-tracker.md) and [triage labels](docs/agents/triage-labels.md) when working with GitHub issues.
- Read the [domain guidance](docs/agents/domain.md) before changing terminology or architectural decisions.

## Agent skills

### Issue tracker

Track issues and specs in GitHub Issues for `CuB3y0nd/memscope`. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the five default triage labels. See `docs/agents/triage-labels.md`.

### Domain docs

Use the single-context layout. See `docs/agents/domain.md`.

## Project constraints

- **Production observation.** Capture evidence at existing Target operation boundaries. Preserve native call counts, arguments, results, and exceptions. Queue evidence without waiting for ingestion or analysis. Serve debug queries from the Journal and its indexes.
- **Experiments and repair.** Run active probes and validate repairs on isolated Target copies. For the MVP, apply patches only to independently authorized, quiescent demo instances after checking native preconditions.
- **Evidence.** Use immutable references for historical observations. Distinguish observed facts, independent check results, and Analyst hypotheses. Mark insufficient evidence as inconclusive.
- **Protocol and transport.** Keep shared protocol types independent of Core, storage, and transport. Route HTTP and MCP through the same Core logic and authorization checks. Update shared fixtures and consumers together when changing cross-language contracts.
- **Rust workspace.** Match implementation crate names and directories using `memscope-<role>`. Inherit workspace lints in each crate.
- **Commits and checks.** Use Conventional Commits 1.0.0 for commit messages. For Rust changes, use the checks in `.github/workflows/rust.yml`.

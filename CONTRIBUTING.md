# Contribute to MemScope

From the repository root, use the pinned Rust toolchain, Node version in `web/.node-version`, Python version in `.python-version`, pnpm, and uv. Run the same checks used by CI.

```sh
./scripts/check
pnpm --dir web exec playwright install chromium
./scripts/check browser
```

The browser command starts the Workbench on a temporary loopback listener with a disposable PostgreSQL Journal. Rust-only, Web-only, Python-only, and Journal-only runs use the `rust`, `web`, `python`, and `journal` command arguments. Python checks use the frozen uv environment, strict mypy, and pytest. The Web build uses TypeScript 7. Its lint tooling has a separate dependency scope for the TypeScript 6 API used by the ESLint parser.

Run the affected checks locally before pushing and include the results in the pull request. While hosted CI is paused, this includes browser acceptance for Server, private worker, and Core changes. When enabled, CI selects checks from the entire pull request or push. Documentation-only changes skip toolchain setup and tests. Shared contracts, deployment or CI changes, unrecognized paths, and an unavailable Git base run the full suite. [Check selection](scripts/ci/scope.py)

To exercise a real memory workload, run a pinned benchmark replay through Mem0, Qdrant, and llama.cpp. Choose the memory behavior and independent expectation first. The deterministic contract fixtures cover duplicate IDs, late references, and unauthorized reads. Keep downloaded datasets under `benchmarks/data/` and retained evaluation evidence under `benchmarks/results/`. Git ignores both paths. [Select and evaluate a case](docs/benchmark-evaluation.md) · [Run a supported benchmark case](examples/benchmark-agent/README.md)

The default checks use local fixtures. Run `./scripts/check mem0` for the native controls with pinned llama.cpp models and disposable Qdrant and SQLite storage. Record actual results, configuration, and evidence coverage for live integration runs. [Native Mem0 checks](tests/integration/backends/mem0/README.md)

Follow Google Python Style. Use Google-style docstrings for public interfaces and group modules by responsibility. Run `./scripts/check python-format` to format the repository's Python code and `./scripts/check python-lint` to lint it. Both use the same root Ruff configuration as CI. Run `./scripts/check python` for formatting verification, lint, strict mypy, and tests. [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html)

## Pick a task

Start with an unblocked GitHub issue. Use the roadmap to check which user action and evidence the issue must deliver. Use glossary terms in the change and its tests. [GitHub Issues](https://github.com/CuB3y0nd/memscope/issues) · [Roadmap](docs/roadmap.md) · [Glossary](GLOSSARY.md)

Match new Rust crate names and directories using `memscope-<role>` and inherit the workspace lints. For changes to the Journal or its interfaces, consult the [architecture](docs/architecture.md) and [Journal contract](docs/journal-contract.md). Qualify [registered checks](docs/checks.md) against actual authorized evidence. Reproduce retired checks only from the frozen Git revision. Run `./scripts/check journal --observation` when changing the passive capture boundary.

Group source files by the responsibility they implement. Keep entry points focused on assembly and keep shared types at the boundary that owns their meaning. Use short, coherent Rust import groups and let `rustfmt` format them. Keep small private tests beside the implementation. Exercise public behavior in the owning crate's `tests/` directory and reserve repository integration fixtures for cross-component guarantees. Keep runtime code independent of test packages.

Keep product code in its owning package under `crates/`, `python/`, or `web/`. Put example application behavior under `examples/` and benchmark inputs, evaluation, and demo orchestration under `benchmarks/`. Examples and benchmarks exercise the product interfaces. Move behavior into a product package when its callers need it in normal deployments.

Keep the Workbench's Tailwind entry at `web/src/ui/styles.css`. Put base styles and semantic theme tokens there, reusable controls and layout in `web/src/ui/`, and feature styles beside the feature. Use utilities for local layout and group related selectors or responsive behavior in the owning stylesheet. Put shared presentation logic with the domain it describes so pages can use it without importing another page.

Keep integration-specific knowledge in the integration that verifies it. Dependency locks pin a reproducible build. The adapter owns the versions and capabilities backed by its tests. An upgrade rechecks those capabilities at the native boundary. Name limits for what they measure and test what happens when they are reached. Use a shared abstraction when its callers rely on the same behavior.

Keep MemScope-owned package and contract identifiers at their initial versions until the first release. Change the current schema and its consumers together and recreate disposable development databases when needed. Add compatibility handling only for published contracts. [Development version policy](docs/adr/0004-share-core-across-transports.md)

Review a change by tracing one real request from its entry to its result and evidence. Check that authorization, side effects, and failure behavior are visible at their owning boundaries. Adding a backend should primarily change its adapter and qualification tests. Extend shared contracts when the new behavior has meaning beyond one integration.

Place package tests with their owning code. Keep shared protocol fixtures and cross-component acceptance in the repository root's `tests/` directory. Test observable behavior at the narrowest entry point that can detect a regression. Exercise real integration seams for outcomes that depend on wiring, authorization, native state, or isolation. Share setup where cases need the same conditions.

Document exported and nontrivial internal interfaces in English. Cover inputs, results, defaults, errors, and side effects where they affect callers. Describe evidence and authorization boundaries at the interface that enforces them. Use Rustdoc for Rust, Google-style docstrings for Python, and JSDoc for TypeScript exports. A short description is enough for a simple contract. Use the [project checks](#contribute-to-memscope) to validate documentation coverage, format, and links.

Write development documentation and benchmark reports in English.

When reporting benchmark results in documentation or issues, identify the tracked workload, tested configuration, and steps to reproduce the result. Keep identifiers for private runs and hashes of local reports with their evidence files.

When a change affects MVP scope or release eligibility, update the [architecture](docs/architecture.md), [roadmap](docs/roadmap.md), linked issue criteria, and verification evidence together.

## Name your branch

Create one branch per independently reviewable change. Base it on the latest `master` unless the change depends on another unmerged branch. Use `TYPE/ISSUE-SUMMARY` for tracked work and `TYPE/SUMMARY` for work without an issue. This convention applies to new contributor work branches. [GitHub flow](https://docs.github.com/en/get-started/using-github/github-flow)

- Choose a prefix that describes the main change. Use `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, or `chore` as appropriate. Use `prototype` for a throwaway exploration.
- Use lowercase English words separated by hyphens in the summary. Include the numeric issue number immediately after the slash when the branch works on a tracked issue.
- Describe the outcome. Examples include `feat/18-capture-task-start`, `fix/19-scope-capture-gaps`, and `docs/clarify-benchmark-setup`.

Check that Git accepts the name before creating the branch. [Git branch-name validation](https://git-scm.com/docs/git-check-ref-format)

```sh
git check-ref-format --branch fix/19-scope-capture-gaps
```

## Write commit messages

Use Conventional Commits. Separate the subject, body, and any footers with blank lines. [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)

Include an English body for changes to behavior, shared contracts, stored data, or CI. Wrap body lines at 80 characters in both branch commits and squash commits. Explain the problem and why the change addresses it. Record compatibility, migration, or rollout effects when they apply. Mention the checks you ran when they help explain the result. For a small, self-explanatory edit, the subject is sufficient.

Put issue references in a footer such as `Refs: #16`. Use `BREAKING CHANGE: ...` to describe the impact and any migration steps for a breaking change.

```text
fix(benchmarks): preserve replay status during cleanup

A failed Compose teardown could hide the Target exit status and leave
temporary files behind. Preserve the original failure, report teardown
errors separately, and still attempt local cleanup.

Tested with ./scripts/check python.

Refs: #16
```

## Submit a pull request

Use a pull request for each independently reviewable outcome, regardless of repository membership or permissions. Group tightly related changes under the same acceptance criteria and squash them together when merging. Open a draft while its acceptance checks are in progress and mark it ready after they pass. The repository owner reviews the change and decides when and how to merge. Reserve exceptions to review for the repository owner's explicit decision.

## Title your pull request

Use `TYPE[(SCOPE)][!]: SUMMARY` for contributor-authored pull requests. Choose the Conventional Commits type for the main change. Add a scope when it identifies the component and use `!` for a breaking change. Write a short English summary that starts with a verb. Check that the title still describes the change before merging. [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)

- `ci: select checks from changed files`
- `fix(collector): preserve pending gaps on shutdown`
- `docs: clarify benchmark acceptance`

Describe the motivation and verification in the pull request description. Put issue references there too. Use `Closes #19` when merging into `master` completes that issue and `Refs #3` for partial work. [Link a pull request to an issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)

# Contribute to MemScope

From the repository root, use the pinned Rust toolchain, Node version in `web/.node-version`, Python version in `.python-version`, pnpm, and uv. Run the same checks used by CI.

```sh
./scripts/check
pnpm --dir web exec playwright install chromium
./scripts/check browser
```

The browser command starts the Workbench on a temporary loopback listener with a disposable PostgreSQL Journal. Rust-only, Web-only, Python-only, and Journal-only runs use the `rust`, `web`, `python`, and `journal` command arguments. Python checks use the frozen uv environment, strict mypy, and pytest. The Web build uses TypeScript 7. Its lint tooling has a separate dependency scope for the TypeScript 6 API used by the ESLint parser.

To exercise a real memory workload, run a pinned benchmark replay through Mem0, Qdrant, and Ollama. The deterministic contract fixtures cover duplicate IDs, late references, and unauthorized reads. Keep official datasets in the ignored benchmark data directory or another local location. [Run a benchmark case](examples/conversation-agent/README.md) · [Current development and dependency gates](docs/development.md)

The default checks use local fixtures. Run `./scripts/check mem0` for the native controls with pinned Ollama models and disposable Qdrant and SQLite storage. Record actual results, configuration, and evidence coverage for live integration runs. [Native Mem0 checks](tests/integration/mem0/README.md)

## Pick a task

Start with an unblocked GitHub issue. Use the roadmap to check which user action and evidence the issue must deliver. Use glossary terms in the change and its tests. [GitHub Issues](https://github.com/CuB3y0nd/memscope/issues) · [Roadmap](docs/roadmap.md) · [Glossary](GLOSSARY.md)

Match new Rust crate names and directories using `memscope-<role>` and inherit the workspace lints. For changes to the Journal or its interfaces, consult the [architecture](docs/architecture.md) and [Journal contract](docs/journal-contract.md).

Write development documentation and benchmark reports in English.

When a change affects MVP scope or release eligibility, update the [architecture](docs/architecture.md), [roadmap](docs/roadmap.md), linked issue criteria, and verification evidence together.

Use Conventional Commits for commit messages. Describe changes and verification in the pull request. [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)

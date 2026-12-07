# Development status and acceptance

The local development build replays benchmark conversations through Mem0 and lets you inspect the recorded writes, recalls, model context, and answers in the Journal. Use the checks and results here to reproduce the behavior and the roadmap to find the remaining work. [Architecture](architecture.md) · [Journal API](journal-contract.md) · [Roadmap](roadmap.md)

## Verified local development

- The trusted launcher checks the source digest and builds a container from code, locked dependencies, and the local model profile. It mounts exactly one prepared history prefix and question into the Target. The Target receives the ingest credential. Raw data, source mappings, evaluator files, and read and database credentials stay on the host.
- LongMemEval Oracle task `01493427` reached the exact write, recall slot, model context, and recorded response through Mem0, Qdrant, SQLite, and Ollama. The two source sessions produced 19 native results. The later question returned three recall hits, and the first hit reached the model request. The recorded answer matched the separately reviewed reference.
- LongMemEval Oracle task `031748ae` retained 20 committed events at a fixed Journal boundary plus the available Run evidence. The export matched the authenticated Journal pages. An independent source-based review found an unsupported earlier count in the recorded answer. The earlier write preserved the count without the required relation, and the top three recall hits lacked that fact. The raw extraction response and the effect of a context change remain unverified. [Replay acceptance record](https://github.com/CuB3y0nd/memscope/issues/3#issuecomment-7472216765)
- The pinned manifests prepare six Oracle smoke tasks, 12 Oracle development questions, six disjoint S histories, and two questions in each of two disjoint LoCoMo conversations. Preparation verifies conversion, cutoff, and separation. See evaluation run records for executed cases.
- LoCoMo task `conv-30#0` ran through the same executable with both original speaker identities. All 19 source sessions produced 177 native results and the later question returned three recall hits. The first hit resolved from the model request to its native write. The recorded answer omitted the reference date. Its evidence is available for diagnosis, and the cause requires independent investigation. A container inspection confirmed that the raw input, evaluator directory, read credential, and database URL were absent. [Benchmark inputs and permitted use](../benchmarks/README.md)
- The local Journal exposes exact versions, original capture events, fixed pagination, verified uses, current-state uncertainty, and HTTP/MCP reads within one database-bound source. Controlled PostgreSQL tests exercise late evidence, duplicates, conflicting payloads, authorization, and offline rebuild.
- The native controls use the same Mem0 configuration as the reference Target. They verified the two empty extraction outcomes, native recall with a full capture queue, same-ID update and delete across Qdrant restarts, and a completed vector deletion followed by a failed SQLite history write. [Native checks](../tests/integration/mem0/README.md)

## Locked dependencies and roles

| Area | Verified implementation or future gate |
| --- | --- |
| Rust and browser | Rust 1.99.1, Axum 0.8.9, SQLx PostgreSQL, official rmcp 3.12.1, and Node.js 26.13.1 with pnpm 12.23.0. The actual dependency graph is locked in Cargo.lock and pnpm-lock.yaml. The local browser uses strict TypeScript and same-origin JSON validation. |
| Target and storage | Python 3.14.10 container, uv 0.13.5, Mem0 2.2.1, qdrant-client 1.20.0, SQLite in the Python runtime, Qdrant 1.20.3, PostgreSQL 19.0, and local Ollama 0.40.19 in the verified environment. The image references, uv.lock, and model profile pin the implementation. |
| Protocol and operations | The development HTTP API and event schema stay at v1. Standard-library benchmark loaders sit outside Core. Full Rust-derived JSON Schema and its cross-language conformance tests belong to the protocol gate. |
| Internal observability | Use internal logging independently of the Journal. An optional OpenTelemetry integration can correlate valid authorized existing context after verification. It leaves Memory IR, tracing providers, sampling, and customer instrumentation ownership intact. |
| Release supply chain | Verify license, vulnerability, and maintenance evidence. Use cargo-deny, pip-audit, pnpm audit, and an SBOM for the actual release artifacts. Benchmark data rights are reviewed separately from code and model terms. |

[Model profile](../examples/conversation-agent/model-profile.json) · [Target image definition](../deploy/containers/conversation-agent.Dockerfile) · [Compose services](../deploy/compose.yaml) · [Development checks](../CONTRIBUTING.md)

## Acceptance commands

Run contract, loader, and implementation checks with `./scripts/check`. Run `./scripts/check browser` for real HTTP, MCP, browser navigation, and PostgreSQL rebuild. These checks run without local model calls. Run `./scripts/check mem0` for the native controls with local Ollama and disposable Compose storage. Use a benchmark manifest to run an original history and task. [Run a benchmark case](../examples/conversation-agent/README.md)

The development container verifies a file-mount boundary for trusted Target code with local host networking. The Runner gate requires separately verified filesystem, network, credential, time, and budget isolation for active experiments.

## Open development work

- Complete the Benchmark-derived extraction, recall, and structured-output counts. Run the frozen S and formal LoCoMo tasks under an independently frozen evaluation configuration. Keep provenance and review outcomes distinct from confirmed native fault labels.
- Complete source, scope, and coverage enforcement around the Journal. Implement the registered deterministic checks `tenant_access`, `current_fact`, and `task_assertion`. Record natural-language evaluation methods, versions, and uncertainty separately from deterministic verdicts. [Evidence queries](https://github.com/CuB3y0nd/memscope/issues/4) · [Independent checks](https://github.com/CuB3y0nd/memscope/issues/5)
- Verify MemTraceBench artifact access, pin a trace subset, and implement the offline importer. Evaluate source mappings in the original trace with held annotations. [Offline attribution](https://github.com/CuB3y0nd/memscope/issues/12)
- Verify the frozen native baseline, independent restoration, and real budget handling before enabling repair experiments. Keep actual artifact IDs and replay conditions in the manifest. Verify Codex authentication, egress, and provider spending controls before enabling Analyst calls. [Runner](https://github.com/CuB3y0nd/memscope/issues/6) · [Analyst](https://github.com/CuB3y0nd/memscope/issues/9)
- Verify authorized evidence retention and offline recovery, then complete the authenticated Workbench flows against their real services. Use the roadmap to match each release level to its required capabilities and evidence. [Evidence lifecycle](https://github.com/CuB3y0nd/memscope/issues/14) · [Workbench](https://github.com/CuB3y0nd/memscope/issues/15) · [Release gates](roadmap.md#evaluation-and-release)
- Review public safety benchmark availability and admission. The MemSecBench paper documents lifecycle evaluation, and release terms for a usable dataset remain to be verified. MemPoison publishes MIT-licensed code and CC BY 4.0 data, with native Target admission still pending. PersistBench provides tasks for given memory conditions, which require separate provenance before use as native persistence evidence. [MemSecBench](https://arxiv.org/abs/2607.27080) · [MemPoison release terms](https://github.com/resautu6/MemPoison#open-source-notes) · [PersistBench](https://github.com/ivaxi0s/PersistBench)

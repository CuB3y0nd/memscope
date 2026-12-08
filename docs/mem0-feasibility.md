# Mem0 and local model feasibility

The reference Target uses Mem0 OSS, Qdrant, and SQLite. Its pinned Ollama profile uses Qwen 3 4B Instruct for extraction, Qwen 3 Embedding 0.6B for vectors, and Qwen 3.5 9B for answers. The replay checks the local model digests against the profile. Run Ollama with at least 16,384 context tokens. [Model profile](../examples/reference-agent/model-profile.json) · [Replay setup](../examples/reference-agent/README.md)

## Verify the backend and the models

Run native controls for committed writes, legal scope filters, a same-ID update, and deletion across a restart. These controls keep native state and expected outcomes precise. Compare extraction schema validity, fact preservation, native recall, and the Target's response contract on the frozen HaluMem development cohort. The measured counts apply to the tested model and backend configuration. [Native control commands](../tests/integration/backends/mem0/README.md) · [Model feasibility procedure](../benchmarks/README.md#measure-model-feasibility) · [Acceptance thresholds](roadmap.md#feasibility-gates)

Mem0 can represent a semantic fact change with two native IDs. Inspect the writes that actually occurred. A direct version transition requires evidence of the preceding and resulting versions of the same native identity. Verify each application's authorization against an independent source. [Native capture boundaries](mem0-capture.md)

The reference environment uses dense retrieval. Mem0 2.2.1 can use FastEmbed for Qdrant BM25 sparse vectors and keyword reranking. Evaluate that option as a separate configuration with rebuilt collections, top-k recall of independently verified facts, and separate measurements for write and search latency. [Qdrant adapter](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/vector_stores/qdrant.py#L94-L125) · [Recall implementation](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L1643-L1704)

## Interpret a failed model assessment

For a missing fact, compare the original authorized input with the extraction request, raw response, and confirmed writes. A valid empty list, a truncated response, an attribution error, and a successful native write are separate observations. Use the completion reason and actual token counts to identify a token-limit stop. [Native extraction probe](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)

The Reference Target requests three native recall slots and submits the first hit to the answer model. A required fact can be present in a lower slot and absent from the submitted request. Match the actual request to its verified original hit before assessing the answer. [Review extraction and recall](../benchmarks/README.md#interpret-the-evidence)

### Compare answer models on the same evidence

Use a disposable Target and preserve the exact submitted evidence for each arm. Fix the history boundary, independent evaluator, effective request settings, and repetitions before the comparison. For a complete-context control, supply all required facts from the independent source in a separate authorized run. Inspect both serialized requests to confirm what each model received. Report the response shape separately from answer correctness. [Case classification](benchmark-evaluation.md#classify-the-recorded-result)

### Measure the extraction token budget

The probe records the response completion reason and Ollama's available input and generated token counts. Compare them to both the context window and generation limit. When increasing generation budget, rerun with fixed input and otherwise identical model and native storage settings. Compare the raw schema, required facts, and confirmed native effects. [Run the extraction probe](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)

## Verify source session time separately from native record time

For a historical session, inspect the exact source timestamp and the date seen by the extraction request. Use an independent expectation for any relative date. Check the returned extraction, confirmed writes, and actual recall. Native creation and modification timestamps report when Mem0 wrote the record. The Journal records its separate receipt time. [Journal timestamp fields](journal-contract.md#observation-fields) · [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

## Retire the historical date workaround

For a dated session, the replay adapter sets Mem0's observation date at its existing extraction call and preserves native creation and modification times. The answer client uses a source question date when the benchmark provides one. For a session without a timestamp, the adapter uses the native processing date. Record the time policy with the configuration used for each comparison. [Reference Target](../examples/reference-agent/run.py) · [Upstream date issue](https://github.com/mem0ai/mem0/issues/4963)

The compatibility code verifies the pinned Mem0 OSS 2.2.1 request format. When a release addresses the upstream issue, verify its native path in a clean environment using a source date that differs from the processing date. Check the serialized extraction request, confirmed write, actual recall, and native record creation time. Remove the workaround and its version-specific tests with the Mem0 lockfile update. Keep the time and provenance checks. [Upstream fix](https://github.com/mem0ai/mem0/pull/5949) · [Date adapter tests](../examples/reference-agent/tests/test_observation_time.py)

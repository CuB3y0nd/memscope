# Mem0 and local model feasibility

The development preview runs Mem0 OSS, Qdrant, SQLite and Ollama. The existing pinned replay evidence uses Qwen 3 4B Instruct for extraction, Qwen 3 Embedding 0.6B for vectors, and Qwen 3.5 9B for answers. The launcher checks the model digests. Follow the replay setup for the Ollama context settings used in those runs. [Model profile](../examples/reference-agent/model-profile.json) · [Replay setup](../examples/reference-agent/README.md)

## Verify the backend and the models

Run native controls for committed writes, legal scope filters, a same-ID update, and deletion across a restart. These controls keep native state and expected outcomes precise. Compare extraction schema validity, fact preservation, native recall, and the Target's response contract on the frozen HaluMem development cohort. Treat the development replay counts as evidence for their exact configuration. A full model qualification requires the separate thresholds below. [Native control commands](../tests/integration/backends/mem0/README.md) · [Model feasibility procedure](../benchmarks/README.md#measure-model-feasibility) · [Release criteria](roadmap.md#release-criteria)

Mem0 can represent a semantic fact change with two native IDs. Inspect the writes that actually occurred. A direct version transition requires evidence of the preceding and resulting versions of the same native identity. Verify each application's authorization against an independent source. [Native capture boundaries](mem0-capture.md)

The reference environment uses dense retrieval. In Mem0 2.2.1, FastEmbed is optional support for sparse keyword retrieval in Qdrant. Evaluating that option would change the native retrieval configuration and require rebuilt collections, independently checked Top-K recall and separate measurements of write and search latency. Keep it outside the locked profile for debugger acceptance. [Qdrant adapter](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/vector_stores/qdrant.py#L94-L125) · [Recall implementation](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L1643-L1704)

## Interpret a failed model assessment

For a missing fact, compare the original authorized input with the extraction request, raw response, and confirmed writes. A valid empty list, a truncated response, an attribution error, and a successful native write are separate observations. Use the completion reason and actual token counts to identify a token-limit stop. [Native extraction probe](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)

In the verified development profile, the Reference Target requests three native recall slots and submits the first hit to the answer model. A required fact can be present in a lower slot and absent from the submitted request. Match the actual request to its verified original hit before assessing the answer. [Review extraction and recall](../benchmarks/README.md#interpret-the-evidence)

## Qualify a model change

Start with the reference candidate for the affected role. Use Qwen 3 4B Instruct for extraction, Qwen 3 Embedding 0.6B for vectors, and Qwen 3.5 9B for Target answers. The reference model profile identifies the precise builds that produced the existing evidence. Qualify Qwen 2.5 7B Instruct as an extraction compatibility control or a fitted quantized Gemma 4 or GPT-OSS build as a quality control when a specific finding calls for one. Keep the embedding build fixed during generation-model comparisons and rebuild the matching index when comparing embeddings. Record the exact model digest, quantization, effective context and generation limits, latency, and resource usage. [Reference model profile](../examples/reference-agent/model-profile.json)

| Observed boundary | Smallest useful comparison |
| --- | --- |
| An expected fact is absent from a confirmed write, the eligible recall, or the actual request | Inspect the corresponding native operation and its input and output. Test the suspected memory boundary while the answer model stays fixed. |
| A raw response is truncated, malformed, or rejected by the declared output contract | Verify actual request settings and the completion reason. Hold the model fixed and vary only the supported output format or token budget implicated by the evidence. |
| A complete extraction repeatedly loses or distorts an independently verified fact, or a model repeatedly fails with all required context supplied | Compare one quantized candidate in the affected role under the same independent criteria and declared resource budget. Require improvement on held cases and preservation of normal cases before changing the reference profile. |

Declare the question, control, and stopping condition before running a comparison. Pin or rebuild the native state when extraction changes. For answer-only comparisons, reuse the same permitted model input and native baseline. Qualify a profile change separately from debugger acceptance. [Model qualification](https://github.com/CuB3y0nd/memscope/issues/24)

### Compare answer models on the same evidence

Use a disposable Target and preserve the exact submitted evidence for each arm. Fix the history boundary, independent evaluator, effective request settings, and repetitions before the comparison. For a complete-context control, supply all required facts from the independent source in a separate authorized run. Inspect both serialized requests to confirm what each model received. Report the response shape separately from answer correctness. [Case classification](benchmark-evaluation.md#classify-the-recorded-result)

### Measure the extraction token budget

The probe records the response completion reason and Ollama's available input and generated token counts. Compare them to both the context window and generation limit. When increasing generation budget, rerun with fixed input and otherwise identical model and native storage settings. Compare the raw schema, required facts, and confirmed native effects. [Run the extraction probe](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)

### Compare calculation conditions

Use the same qualified application with calculation disabled and enabled. Keep the case, reference date, baseline, model, and independent expectation fixed and record the effective tool declaration separately. Compare absence of memory, actual recall, and independently supplied sufficient context where each control resolves the hypothesis. Capture real tool calls, results and limits. Evaluate calculation and reasoning separately from extraction, retrieval, and injection.

## Verify source session time separately from native record time

For a historical session, inspect the exact source timestamp and the actual extractor request, including original roles, dates, and the supplied observation and current dates. Qualify synchronous and asynchronous behavior separately. Use an independent expectation for any relative date. Check the returned extraction, confirmed writes, and actual recall. Keep native metadata and physical receipt separate from the extractor's reference time. [Journal timestamp fields](journal-contract.md#observation-fields) · [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

## Retire the historical date workaround after qualification

The pinned compatibility path in the Reference Target supplies the observation date at the actual extraction call when the input establishes it. Check which date fields reached the model before classifying a time-sensitive result. Preserve the underlying source time and the actual native timestamps. An unavailable time or precision restricts evaluation. Keep the unmodified native control and the time-adapted profile as independently frozen configurations. [Reference Target](reference-agent.md#use-actual-business-time) · [Upstream date issue](https://github.com/mem0ai/mem0/issues/4963)

The adaptation is scoped to the pinned Mem0 OSS 2.2.1 request format. When qualifying an upstream replacement, verify its native path in a clean environment using a source date that differs from the processing date. Check the serialized extraction request, confirmed write, actual recall, and native record creation time. Remove the workaround and its version-specific tests with the Mem0 lockfile update. Keep the time and provenance checks. [Upstream fix](https://github.com/mem0ai/mem0/pull/5949) · [Date adapter tests](../examples/reference-agent/tests/memory/test_observation_time.py)

## Acceptance for the locked profile

Use declared development inputs to measure at least 19 of 20 schema-valid extractions, 18 of 20 fact-and-qualifier-preserving samples, 18 of 20 recall cases with required evidence at the chosen Top-K, all legal-filter controls, and 11 of 12 outputs meeting the declared contract. Test an authorized complete-context control separately. Record actual token use, latency, resource use, unexpected network behavior, and whether the native state can be read after restart.

Verify Replace and Remove against the real disposable backend. Qualify Create against direct native insertion with `infer=False`, scoped recall and durable state before enabling it. Report unavailable capabilities and their unmet evidence gates. Diagnose each failure at its extraction, native state, recall, context or model boundary before changing the reference configuration. [Release criteria](roadmap.md#release-criteria)

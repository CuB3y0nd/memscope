# Mem0 and local model feasibility

The reference Target uses Mem0 OSS, Qdrant, and SQLite with Qwen 3 4B Instruct for extraction, Qwen 3 Embedding 0.6B for vectors, and Qwen 3.5 9B for answers. The replay checks local Ollama digests against a versioned model profile. That profile specifies the 1,024-token extraction budget and 1,024-dimensional collection. Run with at least 16,384 context tokens in Ollama. [Model profile](../examples/conversation-agent/model-profile.json) · [Run a benchmark case](../examples/conversation-agent/README.md)

## Verify the backend and the models

Run native controls to check confirmed writes, scope filters, same-ID update, and delete across restart. The controls use small fixed inputs so the test can attribute an observed effect to a precise native operation. Use the response and store evidence to distinguish a valid empty extraction from one interrupted by its token limit. [Native control commands](../tests/integration/mem0/README.md) · [Capture boundaries](mem0-capture.md)

Use the frozen benchmark histories for feasibility counts and independent model evaluation. The verified local LongMemEval Oracle and LoCoMo runs exercised inferred writes, cross-session top-three recall, the actual answer request, and structured output through the same Target. Record each run against its frozen inputs before counting it toward the extraction, recall, and output thresholds. [Verified local runs](development.md#verified-local-development) · [Feasibility gates](roadmap.md#feasibility-gates)

The development extraction probe reads the existing local Ollama response before Mem0 parses it. It records the response alongside the native results and confirmed writes for the same session. Apply the schema check to the original content with its completion reason. Use the independent source turns to judge whether the content preserves the required facts. [Frozen model feasibility cases](../benchmarks/README.md#measure-model-feasibility)

The loader uses original dates to order the history and enforce the task cutoff. The pinned Mem0 OSS `add` API rejects the native `timestamp` parameter, so the extraction prompt uses the run date as its observation date. Compare relative-date extractions with the original source dates and count incorrect dates as fact preservation failures. [History cutoff and normalization](../benchmarks/loaders/longmemeval.py) · [Native ingestion](../examples/conversation-agent/replay/memory.py)

Mem0 can represent a semantic fact change with two native IDs. Inspect the writes that actually occurred. An exact version transition requires evidence of a native update to the same ID. Scoped retrieval verifies native filtering. Application authorization requires its own independent test.

## Interpret a failed model assessment

The frozen Oracle assessment found a shortfall in raw extraction shape, fact preservation, and native recall. Examine the raw reply and the confirmed writes together. The model can exhaust its output budget, and Mem0 can return zero native writes after parsing fails. Mem0 also persists text from replies with malformed attribution fields. [Measured counts](development.md#verified-local-development)

Compare the facts present in confirmed writes, native recall, and the actual request separately. The reference Target requests three native recall slots and sends the first to the answer model. A fact that appears in a later slot can therefore be absent from the answer model's input. Read the saved request before interpreting the answer. The typed answer contract checks the shape, and the independent evaluator checks its meaning. [Recall selection](../examples/conversation-agent/run.py) · [Review recorded evidence](../benchmarks/README.md#interpret-the-evidence)

## Compare complete context

Hold the question, answer prompt, model digest, and options fixed. Compare the captured request fragment with independently verified excerpts from the allowed history. For a relative-time question, include the original question date when it is available as task input. Assess both responses against the same held criteria.

In the isolated comparison, supplying the old and new recipe ratios grounded the explanation of a recipe change. Supplying the original event and question dates corrected a relative-date answer. With complete history excerpts, the same configuration still returned an incorrect sum in one case and an unusable answer string in another. The comparison shows where better evidence affected the result. Failures that persist with complete evidence also require investigation at the answer boundary. The original extraction and recall thresholds remain separate. [Measured results](development.md#verified-local-development)

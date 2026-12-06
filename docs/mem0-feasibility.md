# Mem0 and local model feasibility

The reference Target uses Mem0 OSS, Qdrant, and SQLite with Qwen 3 4B Instruct for extraction, Qwen 3 Embedding 0.6B for vectors, and Qwen 3.5 9B for answers. The replay checks local Ollama digests against a versioned model profile. That profile specifies the 1,024-token extraction budget and 1,024-dimensional collection. Run with at least 16,384 context tokens in Ollama. [Model profile](../examples/conversation-agent/model-profile.json) · [Run a benchmark case](../examples/conversation-agent/README.md)

## Verify the backend and the models

Run native controls to check confirmed writes, scope filters, same-ID update, and delete across restart. The controls use small fixed inputs so the test can attribute an observed effect to a precise native operation. Use the response and store evidence to distinguish a valid empty extraction from one interrupted by its token limit. [Native control commands](../tests/integration/mem0/README.md) · [Capture boundaries](mem0-capture.md)

Use the frozen benchmark histories for feasibility counts and independent model evaluation. The verified local LongMemEval Oracle and LoCoMo runs exercised inferred writes, cross-session top-three recall, the actual answer request, and structured output through the same Target. Record each run against its frozen inputs before counting it toward the extraction, recall, and output thresholds. [Verified local runs](development.md#verified-local-development) · [Feasibility gates](roadmap.md#feasibility-gates)

Mem0 can represent a semantic fact change with two native IDs. Inspect the writes that actually occurred. An exact version transition requires evidence of a native update to the same ID. Scoped retrieval verifies native filtering. Application authorization requires its own independent test.

## Prototype record

The December 2026 prototype trials established two practical constraints. A truncated generation can yield zero new records even when the input contains a fact. A larger generation budget can preserve both statements under separate native IDs. Retrieve the prototype files from commit `ebb710e82063d25f893f8caae21f871deffa8592`. Use the pinned benchmark workloads and native controls for current acceptance.

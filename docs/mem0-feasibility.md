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

## Compare the answer prompt

The Reference Target supplies the same string-valued answer schema in its system message and its Ollama request constraint. It validates the returned object against the existing output contract. The schema describes how the model returns a response. Independent evaluation still determines whether the response answers the question. [Answer request](../examples/conversation-agent/replay/model.py)

For a prompt-only comparison, run each of the 12 frozen development tasks through native extraction and recall. Save the actual outbound answer request and confirm that its fragment matches the Journal and the referenced native write. Replay that request using the prior system prompt, with the question, fragment, schema, model, and options fixed. The paired replay uses the same real recall result and does not run native ingestion a second time.

Use the frozen rubric to review both answers. Keep any requests with independently supplied complete or incomplete evidence outside the native replay counts. Those controls test the model's use of evidence and its willingness to withhold an answer when the evidence is insufficient. [Model feasibility procedure](../benchmarks/README.md#measure-model-feasibility)

With complete evidence, the updated prompt answered both arithmetic questions correctly in all three attempts per case. With only one course provider's count visible, the updated prompt reported two as the overall total in all three attempts. The answer format therefore provides no assurance that the supplied evidence supports the answer.

## Investigate a fact omitted from the request

Look for a Benchmark replay where a required fact is present in a confirmed write and a later recall slot, and absent from the actual answer request. Record the Run, both recall slots, their observed versions, and the independent criterion. If the observed answer fails that criterion, repeat the answer call in isolation with the recorded fragment and with the additional recalled fragment. Keep the model, prompt, schema, and question fixed. Preserve the original text and order of the selected recall slots.

In Oracle case `4c36ccef`, the Journal linked the second hit to its original write and linked the submitted fragment to the first hit. A context-only comparison added the unchanged second hit after the first. Under both the current prompt and the earlier prompt on their respective recorded runs, the two-fragment input yielded the supported answer in three of three attempts. The first-hit input failed in three of three attempts in each run. This isolates a context selection problem for the selected case. Validate any general selection policy on held-out histories and verify the origin of each submitted fragment. [Frozen Oracle selection](../benchmarks/manifests/dev-model-feasibility.json)

## Compare a selection policy on held-out histories

The final six cases in the Oracle development manifest were held out of the prompt and context investigations. Each task used one fresh native recall. In the isolated answer calls, the control received the first hit and the candidate received the longest prefix of exact hits that fit a 2,048-byte UTF-8 budget, including separators. Each fragment resolved to its original write. Both conditions used the pinned Qwen 3.5 9B build, seed 42, and the same request fields apart from the memory fragment. Source-based manual review (version 1) assessed each answer against independent criteria fixed before replay. All seven cases were assessable. [Oracle development manifest](../benchmarks/manifests/dev-oracle.json) · [Model profile](../examples/conversation-agent/model-profile.json)

All three native hits fit in each of the six comparisons, so the observed results apply to first-hit versus top-three input. The model answered two tasks correctly with the first hit and three with the ordered prefix. In case `07741c44`, the third hit distinguished an earlier storage location from a later plan. In two other cases, additional context changed an abstention into an incorrect total or time interval. Each outcome repeated three times. Generalization beyond these development histories remains unverified.

The separate unanswerable control, `2698e78f_abs`, exposed a regression. All three first-hit attempts withheld the answer. With the ordered prefix, all three attempts attributed another person's appointment frequency to the person in the question.

The experiment supports inspecting more than one recall slot when diagnosing failures. The selection policy remains experimental. The Journal preview can associate one recall slot with each run's context. Verify the actual fragment boundaries and their distinct origins before recording multi-fragment requests through the shared contract. [Journal contract](journal-contract.md#observation-fields)

## Trace an omission in one replay

The required duration for the Oracle question about a wait appeared in the original history and the actual extraction request. The extractor returned ten schema-valid records and stopped normally. All ten texts matched confirmed vector writes from that session. The raw reply omitted the duration, which was also absent from the later recall and submitted fragment.

To inspect this boundary, prepare the Oracle question about a wait using the publisher's `question_id` and run the extraction probe on that input. Compare the original turn, the probe's raw extraction response, and its confirmed vector writes. Use the benchmark replay to inspect recall and the answer request. [Select the public question](../benchmarks/README.md#prepare-a-split-or-run-a-task) · [Extraction probe instructions](../tests/integration/mem0/README.md#inspect-a-benchmark-extraction) · [Replay instructions](../examples/conversation-agent/README.md#run-a-case)

## Compare answer models on the same evidence

Replay the actual answer client with the recorded fragment. Use verified lower-ranked recall or an original source turn for a separate context condition. Keep the question, system message, response schema, and request options fixed. Within each context condition, vary only the answer model and record its digest and quantization. Verify the text at the serialized request boundary and score the response separately. A change in the answer can change the behavioral finding. The observed write and recall references still describe the original execution.

The local comparison uses Qwen 3.5 9B (`56671c2ab938`) and Gemma 4 12B (`6114515d63c1`) with Q4_K_M weights, and GPT-OSS 20B (`f38aa0c53da5`) with MXFP4 weights. Use the digest prefixes to check the installed builds. The comparison exercises the shared answer client on local Ollama. Adding a hosted provider calls for separate checks of its actual request and result boundaries, configuration identity, and capture coverage. [Qwen reference profile](../examples/conversation-agent/model-profile.json) · [Ollama Gemma build](https://ollama.com/library/gemma4:12b) · [Ollama GPT-OSS build](https://ollama.com/library/gpt-oss:20b)

Across four Oracle tasks and 48 calls, the actual request hook verified every submitted fragment. All three builds withheld the duration with the original captured fragment and answered correctly when given the relevant source turn. With the same two dates, Gemma and GPT-OSS answered 30 days while Qwen answered 40. In the unanswerable control with added recall, Qwen used another person's information, while Gemma and GPT-OSS withheld the answer. Source-based manual review (version 1) used criteria fixed before the answer-model comparison. Every comparison was assessable, and each condition repeated twice at seed 42. The sample describes the tested builds and inputs. The extraction and recall qualification gates remain open.

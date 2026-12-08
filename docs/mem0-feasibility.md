# Mem0 and local model feasibility

The reference Target uses Mem0 OSS, Qdrant, and SQLite with Qwen 3 4B Instruct for extraction, Qwen 3 Embedding 0.6B for vectors, and Qwen 3.5 9B for answers. The replay checks local Ollama digests against a versioned model profile. That profile specifies the 1,024-token extraction budget and 1,024-dimensional collection. Run with at least 16,384 context tokens in Ollama. [Model profile](../examples/reference-agent/model-profile.json) · [Run a benchmark case](../examples/reference-agent/README.md)

## Verify the backend and the models

Run native controls to check confirmed writes, scope filters, same-ID update, and delete across restart. The controls use small fixed inputs so the test can attribute an observed effect to a precise native operation. Use the response and store evidence to distinguish a valid empty extraction from one interrupted by its token limit. [Native control commands](../tests/integration/backends/mem0/README.md) · [Capture boundaries](mem0-capture.md)

Use frozen development histories with independently verified facts for feasibility counts. The earlier LongMemEval Oracle assessment and LoCoMo compatibility runs exercised inferred writes, cross-session top-three recall, the actual answer request, and structured output through the same Target. Preserve that evidence under its original configuration. Qualify new configurations on the declared development cohort, led by HaluMem-Medium when admitted. Keep the configuration gate separate from formal debugger evaluation. [Verified local runs](development.md#verified-local-development) · [Feasibility gates](roadmap.md#feasibility-gates) · [Benchmark evaluation](benchmark-evaluation.md)

The development extraction probe reads the existing local Ollama response before Mem0 parses it. It records the response alongside the native results and confirmed writes for the same session. Apply the schema check to the original content with its completion reason. Use the independent source turns to judge whether the content preserves the required facts. [Frozen model feasibility cases](../benchmarks/README.md#measure-model-feasibility)

The loader uses original dates to order the history and enforce the task cutoff. Unmodified Mem0 OSS 2.2.1 uses its processing date when resolving relative dates during extraction. The reference replay supplies the original session calendar date through a version-locked compatibility adapter. Compare relative-date extractions with the original source dates and count incorrect dates as fact preservation failures. [Upstream date issue](https://github.com/mem0ai/mem0/issues/4963) · [Reference date adapter](../examples/reference-agent/replay/memory/observation_time.py)

The reference environment uses dense candidate retrieval with BM25 disabled. In Mem0 2.2.1, the Qdrant adapter can use FastEmbed to encode BM25 sparse vectors for writes and issue a keyword query for recall. The synchronous Mem0 search uses those scores to rerank the candidates supplied by semantic search. Evaluate that option as a separate retrieval configuration, with rebuilt benchmark collections and measurements for both top-k evidence and write and search latency. [Pinned Qdrant adapter](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/vector_stores/qdrant.py#L94-L125) · [Pinned recall implementation](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L1643-L1704)

Mem0 can represent a semantic fact change with two native IDs. Inspect the writes that actually occurred. An exact version transition requires evidence of a native update to the same ID. Scoped retrieval verifies native filtering. Application authorization requires its own independent test.

## Interpret a failed model assessment

The frozen Oracle assessment found a shortfall in raw extraction shape, fact preservation, and native recall. Examine the raw reply and the confirmed writes together. The model can exhaust its output budget, and Mem0 can return zero native writes after parsing fails. Mem0 also persists text from replies with malformed attribution fields. [Measured counts](development.md#verified-local-development)

Compare the facts present in confirmed writes, native recall, and the actual request separately. The reference Target requests three native recall slots and sends the first to the answer model. A fact that appears in a later slot can therefore be absent from the answer model's input. Read the saved request before interpreting the answer. The typed answer contract checks the shape, and the independent evaluator checks its meaning. [Recall selection](../examples/reference-agent/run.py) · [Review recorded evidence](../benchmarks/README.md#interpret-the-evidence)

Keep private investigation records outside the checkout. Group independently confirmed cases by their memory fault categories and record the first observed divergence, published task selector, runtime configuration, evidence and independent check. Keep outcomes and unresolved questions linked to the actual run. Identify experimental interventions and answer-model controls. [Case classification](benchmark-evaluation.md#classify-the-recorded-result)

### Review extraction evidence against a held fact

Run the newspaper-vase and Rome dinner questions from the frozen LongMemEval Oracle model feasibility manifest. The publisher's selectors are `8aef76bc` and `4c36ccef`, respectively. Use a fresh store for each case and one attempt each with the pinned model profile and no tools. Hold the original source turn and full fact on the evaluator side. Review the extraction response before inspecting the task answer. [Model feasibility manifest](../benchmarks/manifests/dev-model-feasibility.json) · [Pinned model profile](../examples/reference-agent/model-profile.json) · [Review command](../benchmarks/README.md#review-extraction-evidence)

| Public question | Confirmed writes | Extraction review | Actual model context |
| --- | ---: | --- | --- |
| Newspaper vase sealant | 6 | The complete, schema-valid reply omitted the recommendation for Mod Podge or another sealant. The captured input contains the recommendation and its purpose. | The submitted memory listed the vase among the project ideas and omitted the sealant. The answer abstained. |
| Romantic dinner in Rome | 4 | Two candidates in a schema-valid reply jointly preserved the fact. One located Roscioli in Rome and the other identified it as the romantic dinner recommendation. Exact confirmed writes matched both texts. | Recall returned both records. The model received the general restaurant list and repeated the list in its answer. |

The review assigns the vase omission to the observed extraction response and confirms that the dinner recommendation reached storage. The dinner run shows a separate loss between recall and the model request. The evaluator reports an inconclusive result for incomplete evidence or an unmatched candidate. These two controls verify the review procedure. The aggregate model feasibility counts refer to the prior frozen assessment. [Independent checks](architecture.md#diagnose-with-independent-evidence)

## Compare complete context

Hold the question, answer prompt, model digest, and options fixed. Compare the captured request fragment with independently verified excerpts from the allowed history. For a relative-time question, include the original question date when it is available as task input. Assess both responses against the same held criteria.

In the isolated comparison, supplying the old and new recipe ratios grounded the explanation of a recipe change. Supplying the original event and question dates corrected a relative-date answer. With complete history excerpts, the same configuration still returned an incorrect sum in one case and an unusable answer string in another. The comparison shows where better evidence affected the result. Failures that persist with complete evidence also require investigation at the answer boundary. The original extraction and recall thresholds remain separate. [Measured results](development.md#verified-local-development)

## Compare the answer prompt

The Reference Target supplies the same string-valued answer schema in its system message and its Ollama request constraint. It validates the returned object against the existing output contract. The schema describes how the model returns a response. Independent evaluation still determines whether the response answers the question. [Answer request](../examples/reference-agent/replay/model/answer.py)

For a prompt-only comparison, run each of the 12 frozen development tasks through native extraction and recall. Save the actual outbound answer request and confirm that its fragment matches the Journal and the referenced native write. Replay that request using the prior system prompt, with the question, fragment, schema, model, and options fixed. The paired replay uses the same real recall result and does not run native ingestion a second time.

Use the frozen rubric to review both answers. Keep any requests with independently supplied complete or incomplete evidence outside the native replay counts. Those controls test the model's use of evidence and its willingness to withhold an answer when the evidence is insufficient. [Model feasibility procedure](../benchmarks/README.md#measure-model-feasibility)

With complete evidence, the updated prompt answered both arithmetic questions correctly in all three attempts per case. With only one course provider's count visible, the updated prompt reported two as the overall total in all three attempts. The answer format therefore provides no assurance that the supplied evidence supports the answer.

## Investigate a fact omitted from the request

Look for a Benchmark replay where a required fact is present in a confirmed write and a later recall slot, and absent from the actual answer request. Record the Run, both recall slots, their observed versions, and the independent criterion. If the observed answer fails that criterion, repeat the answer call in isolation with the recorded fragment and with the additional recalled fragment. Keep the model, prompt, schema, and question fixed. Preserve the original text and order of the selected recall slots.

For the Oracle question about a dinner recommendation, the Journal linked the second hit to its original write and linked the submitted fragment to the first hit. A context-only comparison added the unchanged second hit after the first. Under both the current prompt and the earlier prompt on their respective recorded runs, the two-fragment input yielded the supported answer in three of three attempts. The first-hit input failed in three of three attempts in each run. This isolates a context selection problem for the selected case. To replay it, select the publisher's `question_id` `4c36ccef` from the frozen Oracle selection. Validate any general selection policy on held-out histories and verify the origin of each submitted fragment. [Frozen Oracle selection](../benchmarks/manifests/dev-model-feasibility.json)

### Follow the Rome recommendation through recall

Replay the same Rome dinner question once on a fresh Mem0 instance using the pinned model profile in direct mode. Save the trace and Journal. On the evaluator side, use the independently reviewed location and recommendation candidates with the recall review command. [Pinned model profile](../examples/reference-agent/model-profile.json) · [Reproduction steps](../benchmarks/README.md#follow-a-reviewed-fact-through-recall)

The replay confirmed four writes and returned three hits with verified versions. The first hit located Roscioli in the general Rome list. The second identified Roscioli as the romantic dinner recommendation. The serialized request and the Journal both linked the submitted fragment to the first hit. The review reported `not_submitted` for the pair, and the answer repeated the restaurant list. The fixture checks separately cover a recorded recall miss, an unresolved origin, duplicate slots, a capture gap, and an additional provider request.

## Compare a selection policy on held-out histories

The final six cases in the Oracle development manifest were held out of the prompt and context investigations. Each task used one fresh native recall. In the isolated answer calls, the control received the first hit and the candidate received the longest prefix of exact hits that fit a 2,048-byte UTF-8 budget, including separators. Each fragment resolved to its original write. Both conditions used the pinned Qwen 3.5 9B build, seed 42, and the same request fields apart from the memory fragment. Source-based manual review (version 1) assessed each answer against independent criteria fixed before replay. All seven cases were assessable. [Oracle development manifest](../benchmarks/manifests/dev-oracle.json) · [Model profile](../examples/reference-agent/model-profile.json)

All three native hits fit in each of the six comparisons, so the observed results apply to first-hit versus top-three input. The model answered two tasks correctly with the first hit and three with the ordered prefix. For the question about a storage location, the third hit distinguished an earlier location from a later plan. To replay it, select the publisher's `question_id` `07741c44` from the Oracle development manifest. In two other cases, additional context changed an abstention into an incorrect total or time interval. Each outcome repeated three times. Generalization beyond these development histories remains unverified.

The unanswerable appointment-frequency question exposed a regression. All three first-hit attempts withheld the answer. With the ordered prefix, all three attempts attributed another person's appointment frequency to the person in the question. To replay the control, select the publisher's `question_id` `2698e78f_abs` from the Oracle development manifest.

The experiment supports inspecting more than one recall slot when diagnosing failures. The selection policy remains experimental. The Journal preview can associate one recall slot with each run's context. Verify the actual fragment boundaries and their distinct origins before recording multi-fragment requests through the shared contract. [Journal contract](journal-contract.md#observation-fields)

## Trace an omission in one replay

The required duration for the Oracle question about a wait appeared in the original history and the actual extraction request. The extractor returned ten schema-valid records and stopped normally. All ten texts matched confirmed vector writes from that session. The raw reply omitted the duration, which was also absent from the later recall and submitted fragment.

To inspect this boundary, prepare the Oracle question about a wait using the publisher's `question_id` and run the extraction probe on that input. Compare the original turn, the probe's raw extraction response, and its confirmed vector writes. Use the benchmark replay to inspect recall and the answer request. [Select the public question](../benchmarks/README.md#prepare-a-split-or-run-a-task) · [Extraction probe instructions](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction) · [Replay instructions](../examples/reference-agent/README.md#run-a-case)

### Trace the newspaper vase recommendation

Replay the sealant question from the frozen Oracle manifest with the reference model profile.

```sh
uv run --no-project --no-env-file python -m benchmarks.run \
  --manifest benchmarks/manifests/dev-model-feasibility.json --task 8aef76bc
```

Open **Memory extraction** in Timeline. The original conversation and the complete **New messages** fragment contain the recommendation for Mod Podge. The extraction response contains six schema-valid records, including a list of project ideas that mentions the newspaper vase. It omits the sealant recommendation. All six response texts match the associated confirmed writes.

All three native recall slots resolve to those writes. The first contains the vase idea and reaches the actual answer request. The recorded answer abstains. The independent reference accepts Mod Podge or another sealant. The first observed omission is in the extraction response, before persistence and recall. This replay checks the diagnostic path for one frozen case. The aggregate feasibility results retain their original counts. [Frozen Oracle selection](../benchmarks/manifests/dev-model-feasibility.json) · [Verify a saved trace](../examples/reference-agent/README.md#verify-a-saved-trace)

A separate continued-session control used the same original eight turns in three successive adds of two, four, and two turns within one native session. It confirmed ten writes. The sealant recommendation reached a stored record, a native recall slot, and the actual model request. Both delivery arms answered “Mod Podge or another sealant.” Use the recorded batching and recent-message context when reproducing the failure. The delivery control compares delivery behavior. A controlled comparison that varies only batching is needed to isolate its causal contribution. [Reproduce the continued-session control](mem0-capture.md#check-delivery-during-a-continued-conversation)

## Compare answer models on the same evidence

Replay the actual answer client with the recorded fragment. Use verified lower-ranked recall or an original source turn for a separate context condition. Keep the question, system message, response schema, and request options fixed. Within each context condition, vary only the answer model and record its digest and quantization. Verify the text at the serialized request boundary and score the response separately. A change in the answer can change the behavioral finding. The observed write and recall references still describe the original execution.

The local comparison uses Qwen 3.5 9B (`56671c2ab938`) and Gemma 4 12B (`6114515d63c1`) with Q4_K_M weights, and GPT-OSS 20B (`f38aa0c53da5`) with MXFP4 weights. The prefixes identify public Ollama model manifests and can be checked against `ollama list`. The comparison exercises the shared answer client on local Ollama. Adding a hosted provider calls for separate checks of its actual request and result boundaries, configuration identity, and capture coverage. [Qwen reference profile](../examples/reference-agent/model-profile.json) · [Ollama Gemma build](https://ollama.com/library/gemma4:12b) · [Ollama GPT-OSS build](https://ollama.com/library/gpt-oss:20b)

Across four Oracle tasks and 48 calls, the actual request hook verified every submitted fragment. All three builds withheld the duration with the original captured fragment and answered correctly when given the relevant source turn. With the same two dates, Gemma and GPT-OSS answered 30 days while Qwen answered 40. In the unanswerable control with added recall, Qwen used another person's information, while Gemma and GPT-OSS withheld the answer. Source-based manual review (version 1) used criteria fixed before the answer-model comparison. Every comparison was assessable, and each condition repeated twice at seed 42. The sample describes the tested builds and inputs. The extraction and recall qualification gates remain open.

## Measure the extraction token budget

Run the native extraction probe on a prepared benchmark task. Read `input_tokens`, `generated_tokens`, and `finish` from each recorded response. Subtract input and generated tokens from the configured context window to calculate remaining context. Subtract just the generated tokens from the generation limit to calculate remaining generation allowance. Check both alongside the raw response schema, required source facts, and confirmed writes. The standard probe uses the pinned Target profile. [Inspect a benchmark extraction](../tests/integration/backends/mem0/README.md#inspect-a-benchmark-extraction)

On the same Oracle question about a wait, Qwen 3.5 9B received 11,503 input tokens in a 16,384-token window. At a generation limit of 1,024, both attempts stopped at that limit with incomplete JSON and zero writes. Raising only the limit to 2,048 produced a complete response after 1,071 generated tokens. Mem0 wrote ten records, including the required duration. The raw records omitted attribution, so this response still failed the extraction schema check.

Gemma 4 12B and GPT-OSS 20B used all 2,048 generated tokens in their default reasoning modes on the same history. Both left context headroom and returned no final JSON. Check the supported reasoning controls before assigning a generation budget. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

The following isolated comparisons used the same history and a 2,048-token generation limit. All three completed and wrote the required duration, which the native readback confirmed. Gemma omitted the attribution field even though the text was persisted.

| Installed build | Thinking setting | Input tokens | Generated tokens | Context tokens left |
| --- | --- | ---: | ---: | ---: |
| Qwen 3.5 9B Q4_K_M | Off | 11,505 | 536 | 4,343 |
| Gemma 4 12B Q4_K_M | Off | 11,579 | 367 | 4,438 |
| GPT-OSS 20B MXFP4 | Low | 10,829 | 1,274 | 4,281 |

The comparison uses six published Oracle histories and repeats the wait-duration history three times per build. The other histories cover a meeting location, an updated attendance count, a named recommendation, and two event dates. The wait-duration question comes from the Oracle development manifest. The five comparison questions come from the model feasibility manifest. Keep the original session order, embedding build, and native Mem0 configuration fixed. Use a fresh Qdrant collection and SQLite history for each attempt. Set Ollama's context to 16,384 tokens and `num_predict` to 2,048. The comparison sets `think` to `false` for Qwen and Gemma and to `"low"` for GPT-OSS at the test client boundary. [Oracle development manifest](../benchmarks/manifests/dev-oracle.json) · [Model feasibility manifest](../benchmarks/manifests/dev-model-feasibility.json)

The request audit checked 12 matched sets across the three builds. Only the model and thinking settings differed within each set. The native readbacks matched all 300 observed vector writes. Source-based manual review (version 1) used the same criteria for the six histories in each model arm. Every build preserved the wait duration in all three repeats.

| Installed build | Peak input tokens | Peak generated tokens | Fewest unused generation tokens | Fewest context tokens left | Schema-valid responses | Required facts written |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen 3.5 9B Q4_K_M | 12,258 | 1,292 | 756 | 2,916 | 11 of 12 | 3 of 6 |
| Gemma 4 12B Q4_K_M | 12,119 | 442 | 1,606 | 3,823 | 1 of 12 | 3 of 6 |
| GPT-OSS 20B MXFP4 | 11,649 | 2,048 | 0 | 2,880 | 11 of 12 | 3 of 6 |

Qwen and Gemma completed all 12 replies within the generation limit. GPT-OSS reached that limit once with 2,880 context tokens still available. The affected book-drive session returned no final text and had no confirmed writes. The remaining sessions in that history continued through native ingestion.

Reissuing only that GPT-OSS request to Ollama with a 3,072-token generation limit produced a schema-valid response in 2,143 generated tokens. It left 929 tokens under the generation limit and 2,785 tokens in the context window. The response still described the event as “today” without the original date. This isolated request measured completion and response content. Native writes were measured in the full Mem0 comparison above.

Gemma also returned a string inside the memory-record array on the last session of the book-drive history. Ollama completed normally at 134 generated tokens. Mem0 raised an error while reading the array and wrote nothing for that session. A fresh attempt reproduced the final response and error and confirmed 22 earlier vector writes. Inspect the raw response and native receipts independently when a history stops after partial ingestion.

All three extractors received the named sealant in the original recommendation and omitted it from both the raw reply and the confirmed writes. The networking-event request presented the original conversation with the word “today” alongside the replay date. The original session date was absent from the request. All three extractors wrote the replay date for the historical event. These observations locate the named-detail omission in extraction and the missing date before extraction.

The comparison uses test settings on isolated copies. The reference Target uses its pinned model profile. The larger frozen extraction and recall qualification gates remain open. [Pinned model profile](../examples/reference-agent/model-profile.json)

## Verify source session time separately from native record time

The Oracle question about days since a networking event has a source session dated March 9, 2022. To inspect it, select the publisher's `question_id` `8077ef71` from the Model feasibility manifest. Prepare the input once and run the same allowed session in two disposable Targets. Use the same Mem0 OSS, Qdrant, SQLite, Journal, and Ollama configuration in both. For this comparison, the extraction model was Qwen 3.5 9B Q4_K_M, thinking was off, and the context and generation limits were 16,384 and 2,048 tokens. [Model feasibility manifest](../benchmarks/manifests/dev-model-feasibility.json) · [Prepare a benchmark task](../benchmarks/README.md#prepare-a-split-or-run-a-task)

In the second run, give Mem0's per-call `prompt` argument the original session date and direct it to resolve the new messages' relative dates against that date. Preserve the native call arguments apart from `prompt`. Compare the actual Ollama requests. In this pair, the added custom instruction was the only change and Mem0 supplied the replay day as its built-in observation date in both requests. Both replies completed within budget. Both put the event on the replay day in the raw extraction, the native record, and the recalled text. This candidate failed to preserve the historical date. [Mem0 OSS add and extraction](https://github.com/mem0ai/mem0/blob/v2.2.1/mem0/memory/main.py#L760-L964)

Each run confirmed six vector writes and resolved three actual recall slots in the Journal to their exact versions. Qdrant readback matched the native `created_at` in every write receipt. Those timestamps describe the replay writes. The Journal verified their text and capture references and exposed its own receipt time. The later SDK capture slice preserves native record times separately, and business effective time still requires independent evidence. [Journal timestamp fields](journal-contract.md#observation-fields)

The two Target containers received one prepared task and ingest credentials each. Raw datasets, evaluator files, and Journal read and database credentials stayed outside. The inspection verified a single historical date path through actual writes and recall. Use a separate capability test for a backend's historical observation context, and verify that recording native time preserves known and unknown values for the exact version. [Immutable history ADR](adr/0002-store-immutable-observed-history.md)

## Retire the historical date workaround

For a dated session, the replay adapter sets Mem0's observation date at its existing extraction call. It preserves the current-date field, the original turns, and native creation and modification times. The answer client receives the original question date when the Benchmark supplies it. If a session has no timestamp, the reference reports the missing date and uses the native processing date. Record the observation-date policy with the replay configuration before comparing results. [LongMemEval generation input](https://github.com/xiaowu0162/LongMemEval/blob/main/src/generation/run_generation.py) · [Reference Target](../examples/reference-agent/run.py)

The compatibility code accepts Mem0 OSS 2.2.1 and checks the pinned extraction request format. Its tests run with the locked package. When a release addresses the upstream issue, verify the native path in a clean environment with a session date that differs from the processing date. Check the serialized extraction request, the confirmed write, the actual recall, and the native record creation time. Remove the adapter and its version-specific tests in the same change that upgrades the Mem0 lockfile. Keep the date and provenance checks. [Upstream fix tracking](https://github.com/mem0ai/mem0/pull/5949) · [SDK checks](../examples/reference-agent/tests/test_observation_time.py)

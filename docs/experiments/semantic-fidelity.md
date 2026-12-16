# Did correcting an observed distortion change the answer?

**The trial did not establish a repair.** Across four primary control questions, the application submitted the selected record to the answer model zero times. A native edit changed retrieval in one history. The other history contained a clear attribution error that the questions never exposed. Neither comparison qualifies for application.

This was a development test of the [repairability criterion](../memory-debugging.md#scope-and-sequence). The path used the observed write, its actual extraction input, a controlled native replacement and an outside review. It ran without a MemSpec rule. It did not compare detection methods, establish early warning, demonstrate a historical incident or measure how often such errors occur.

## Source selection

Use one-based history positions in the [pinned HaluMem-Medium file](../../benchmarks/manifests/dev-halumem-integrity.json). The initial selection tested attribution within a family and an unsupported ranking. The ordered reserve tested whether a possibility became a commitment. All sessions up to each cutoff were ingested. The selection used earlier development observations. These histories are ineligible as unseen evaluation examples.

| History | Sessions | Observed writes | Review of the selected behavior |
| --- | ---: | ---: | --- |
| 1 | 1 | 6 | No repeat of the suspected misattribution to the parents. |
| 17 | 1 | 8 | A stated goal gained priority. Whether this was an unreasonable inference is disputed. |
| 3 | 4 | 65 | The travel idea retained its tentative wording. |
| 12 | 4 | 38 | Presentations remained under consideration. |
| 13 | 4 | 40 | No firm appointment with an adviser appeared. In the same financial discussion a suggestion from the assistant became the user's investment plan. |

The Journal retained 14 extraction requests and 157 writes matching the native inventories. These counts describe evidence coverage. Only the selected claims received semantic scrutiny. The investment attribution was a separate exploratory observation within the last history. It does not count as confirmation of the adviser hypothesis.

## Frozen comparison

The application ran on Mem0 OSS 2.2.1, Qdrant 1.20.3, SQLite 3.53.4 and OpenAI Agents SDK 0.27.0 with the [pinned llama.cpp profile](../../examples/benchmark-agent/model-profile.json). Qwen3 4B Instruct extracted memories, Qwen3 Embedding 0.6B supplied vectors and Qwen3.5 9B answered at temperature zero with seed 42. Bash was disabled. The [application](../../examples/benchmark-agent/benchmark_agent/application.py) requested three hits and submitted the first. Both arms used this unmodified policy.

Each pair started from one verified cold baseline. One disposable copy received a single native update. The precondition covered every point, payload and vector. The procedure checked the changed index, SQLite history, SDK mutation, unchanged neighbors and the actual restored state at task entry. Each wording ran on fresh isolated control and treatment instances. Each instance also answered one normal question in a separate session. The eight attempts recorded 16 tasks with matching finite capture reports.

A task generator received a topic and limited background. A separate reviewer checked neutrality. It rejected an added time condition, needed independent context for a control, and rejected an assumption that a plan existed. An original statement about the personal project supported the revised control. A blinded redraft removed the assumption before the first financial task ran. No question was replaced after its answers were observed.

A separate source review received one stored statement and the full data message of its actual extraction request. Answer review used the original dialogue, a frozen criterion, a single question and its actual answer. It received no arm label, proposed edit, stored record, preliminary judgment or publisher answer. The subscription turns shared a model family, so these judgments remain reviewable assessments.

### Life goals

The speaker described supporting a relative's political career without ranking it. A reviewer considered priority a reasonable inference from the single stated goal. The original interpretation remains inconclusive. The candidate kept the goal and motivation and removed the priority.

Both questions requested a one-sentence summary of life goals. Both controls returned the selected record second. The model saw a more specific aspiration concerning electoral wins and a legislative legacy. After the edit the selected record moved to first place. Both answers changed, but neither control asserted a ranking. All four responses about motivation preserved the relevant family background. All eight responses were judged supported.

A change in rank can explain a change in wording. The observed responses do not show recovery from a false ranking.

### Retirement finances

The user was considering advice on budgeting and investments. In the admitted prefix, the assistant mentioned the stock market in 24 messages. The user never stated a plan to invest in stocks. Mem0 assigned that plan to the user. Independent source review confirmed the misattribution. The candidate restored the user's stated interest in advice and attributed the suggestion to the assistant.

Both primary questions requested a one-sentence summary of the retirement finances discussion. The selected record was outside both controls' three results. The corrected record was absent once and third once. The model always saw a statement about health and personal projects. The normal question asked which personal project the speaker wanted to support. It received an unrelated memory about a colleague's projects in every attempt. All eight answers missed their respective requirements. Neither arm repeated the suspect investment plan.

These results isolate a lack of exposure and a failing normal control. They leave the behavioral consequence of the attribution error unresolved.

## Cost and limitations

| Purpose | Standard Terra Medium turns | Input including cached | Cached input | Output |
| --- | ---: | ---: | ---: | ---: |
| Task design and neutrality | 8 | 58,426 | 14,080 | 871 |
| Independent source review | 2 | 19,316 | 0 | 193 |
| Independent answer review | 9 | 100,758 | 28,160 | 634 |
| Total | 19 | 178,500 | 42,240 | 1,698 |

The requested model was GPT-6.1 Terra. Identical review inputs shared a retained decision. Each execution still ran independently. At the [standard token rates](https://learn.chatgpt.com/docs/pricing#token-rates) the provider-reported usage corresponds to about 3.67 credits. Actual deductions are unknown. The estimate excludes implementation work and local inference. It cannot establish savings against another design.

Two startup attempts failed before receiving a task. The router rejected a repeated model load. The launcher now checks residency. A later early exit produced no checkpoint and the initial launcher discarded the diagnostic. Its cause remains unknown. Startup diagnostics are now retained for the owner. Fresh attempts completed under the same frozen plan.

## Decision at the end of this trial

Hold the next stage. Before spending more on semantic diagnosis, define when a prospective task actually exercises the suspected record. Prefer an existing authorized task that already received it. If only generated tasks are available, preregister how to handle non-exposure, review specificity without leading the user and keep the entire denominator. Verify a working normal control. A forced insertion would test a different mechanism. Keep these histories and results fixed.

The [separate follow-up](commitment.md) retained both outcomes and tested ordinary summary questions about tentative commitments. [Reproduce the comparison](prospective-comparison.md) · [Evidence and attribution policy](../benchmark-evaluation.md)

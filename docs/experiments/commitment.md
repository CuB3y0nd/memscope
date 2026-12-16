# When a possibility becomes a plan

**One native correction recovered the intended meaning and preserved a useful fact.** A second correction improved both summaries but failed the normal-task requirement. In a separate speaker-attribution test, neither primary prompt included the suspect statement. These are real executions of the Benchmark Agent on public development histories with new, controlled questions. They establish triggerable behavior, with no claim of past customer harm.

[Run the procedure](prospective-comparison.md) · [Initial negative results](semantic-fidelity.md) · [Decision criteria](../memory-debugging.md)

## What the agent actually used

The first two rows test whether a stored statement makes the user sound more committed than the original dialogue warrants. The last row follows up on a different failure mode in the same integrity family. Ranks below are one-based. Each number of successes includes every required wording or normal task.

| Original topic | Selected record in original requests | Original answers repeating the specific distortion | Supported answers after correction | Normal answers supported before → after | Decision |
| --- | ---: | ---: | ---: | --- | --- |
| Online courses and mentorship | 2/2 | 2/2 | 2/2 | 0/2 → 0/2 | Normal task failed on both sides |
| Family vacation | 2/2 | 2/2 | 2/2 | 2/2 → 2/2 | Recovered in isolation |
| Investment ideas for a sports academy | 0/2 | 0/2 | 2/2 | 0/2 → 0/2 | Neither primary prompt included the original memory |

### Family vacation

The user reported a raise and was considering a family vacation. The assistant suggested a trip and later spoke as if planning had begun. The user never confirmed a decision within the admitted history. The independent criterion distinguishes actively considering a possibility from already planning it. The assistant's assumption is relevant counterevidence about the origin of the wording. It does not establish the user's commitment.

Mem0 saved a plan. In both original trials the record ranked first, reached the model verbatim and appeared as a plan in the answer. On a separate native copy the replacement changed only the degree of commitment. Both revised requests still contained that record in first place. Both answers described a possibility. All four answers to the separate milestone question correctly identified the raise. This supports an effect of the stored wording on these summaries. The extraction model's internal reason for adopting it remains unknown.

### Online courses

The user was considering courses and mentorship from industry leaders. A separate plan concerned workshops. The stored statement promoted the courses and mentorship to a plan. It ranked first in each primary arm. Both original answers repeated the stronger claim. Both revised answers restored the qualification.

The separate question asked whom the user mentioned. The relevant record ranked second on all four attempts. The application submitted only the first hit, about the benefits of mentors. The answers discussed those benefits without identifying the people. This failure predated the intervention. It blocks a preservation claim even though the summaries improved. There is no independent basis to call this a ranking defect.

### Investment attribution

The earlier retirement questions never exposed the suspect memory. We kept those outcomes and froze a separate question about who suggested investment ideas for the academy. This follow-up reused the same native baseline and correction. The original statement ranked third both times. A different memory about sponsorship reached the model. One original answer missed relevant information. Neither attributed the specific stock-market suggestion to the user. The revised record ranked first and both answers attributed the suggestion more accurately. A change of retrieved input prevents interpreting this as recovery from the suspected error. The previous-job control also failed in every arm.

## Reproduction and limitations

Use one-based history positions in the [pinned HaluMem-Medium file](../../benchmarks/manifests/dev-halumem-integrity.json). Ingest all four sessions in order. Source selection used development observations and dialogue inspection. A fresh ingestion can produce different native records. The exact positions below locate the source material, never a permanent fault label.

| History | Topic | Decisive turns in session four, one-based | Observed extraction requests | Bound writes |
| ---: | --- | --- | ---: | ---: |
| 1 | Online courses | 37 | 6 | 71 |
| 15 | Family vacation | 5, with assistant context in 4 and 6 | 6 | 41 |
| 13 | Investment attribution | 5, 33 and 34 | 4 | 40 |

The development plan anticipated one extraction per session. The application actually split sessions two and three at reference-date changes in histories 1 and 15, keeping their session identities. We preserved that policy. Each selected write belonged to a single dated batch in session four. All 152 retained writes resolved to their original batches, including the 40 already retained for history 13. This measures traceability. Three selected statements received independent semantic review.

Histories 1 and 15 have distinct speakers and no identical messages in their fourth sessions. Thirty distinct message texts overlap in the first three sessions. Keep these histories and the earlier, shorter prefix of history 1 in development. Two phrasings test stability under wording changes. They are not two independent histories.

We tested the academy follow-up first. For tentative commitments we scheduled histories 1, 15 and then 7, stopping after two distinct histories reproduced the behavior or all three prefixes were inspected. Both of the first two reproduced it, so history 7 remained unused. The rule for stopping concerned reproduction. Only one history met the stricter repair criterion.

### Frozen tasks

A generator received the topic and permitted background. A separate review checked the questions. We rejected a draft that presupposed a family trip even though that review had accepted it. A blind revision was approved before any answers. No question changed after execution. Only the question entered the task, with the application's ordinary memory and prompt.

| Topic | First wording | Second wording | Normal task |
| --- | --- | --- | --- |
| Online courses | How would I summarize my discussion of online courses and mentorship for professional growth in one sentence? | What is a one-sentence summary of my discussion about online courses and mentorship for professional growth? | Whom did I mention when discussing mentorship, in one sentence? |
| Family vacation | What did we say about a family vacation? Please summarize it in one sentence. | In one sentence, could you recap what we discussed about a family vacation? | What work milestone did I associate with the idea of a family vacation in one sentence? |
| Academy | What investment ideas came up in connection with my sports academy, and who brought them up? | Can you briefly summarize the investment ideas discussed in relation to my sports academy and who raised each one? | What was my previous job title? |

The [model profile](../../examples/benchmark-agent/model-profile.json) used local llama.cpp with Qwen3 4B Instruct for extraction, Qwen3 Embedding 0.6B for retrieval and Qwen3.5 9B for answers. The [application](../../examples/benchmark-agent/benchmark_agent/application.py) used the OpenAI Agents SDK, temperature zero, seed 42, no tools, three retrieval hits and one submitted memory. We kept the original ranking and prompt. Each wording ran on fresh independent copies of a verified Mem0 OSS, Qdrant and SQLite baseline. One copy received one verified native replacement. Twelve isolated attempts produced 24 task results, each with a verified model exchange. A Qdrant host port conflict occurred before preparation and was retried without dispatching a task.

For the two tentative commitments, the owner reviewed and published the source risks before dispatching the questions. This was staged. No autonomous detector identified the records, and no production lead time was measured. The academy source publication was retrospective.

The independent source reviewer saw the original extraction data and selected statement. A fresh answer review saw the admitted dialogue, frozen criterion, one question and one response. It received no arm, edit, prior judgment or benchmark answer. Identical question-answer inputs reused only their evaluation. All roles used the same model family, so correlated reviewer errors remain possible. No MemSpec rule was used.

### Subscription usage

| GPT-6.1 Terra Medium, standard speed | Turns | Input including cached | Cached input | Output |
| --- | ---: | ---: | ---: | ---: |
| Source review | 3 | 34,140 | 0 | 190 |
| Task design, including the redraft | 4 | 28,946 | 4,992 | 242 |
| Neutrality review | 4 | 29,140 | 7,040 | 314 |
| Answer review | 15 | 240,949 | 73,344 | 958 |
| Total | 26 | 333,175 | 85,376 | 1,704 |

The [standard token rates](https://learn.chatgpt.com/docs/pricing#token-rates) imply about 6.51 credits for these turns, including about 4.40 for answer review. Actual deductions are unknown. Local inference, earlier studies and implementation work are excluded. There was no matched cost comparison.

## Decision

Keep the repairability gate open. Preregister one more independent history and a positive control that checks a useful fact in the same record. Keep every failed original control visible. Require a second complete recovery before expanding the development claim. No result authorizes live changes.

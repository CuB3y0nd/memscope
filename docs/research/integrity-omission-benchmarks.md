# Benchmark evidence for memory omissions

A material omission removes a fact, qualifier, or exception needed for a
later decision. To attribute an omission to a write, compare the authorized
source with the committed record or a complete scoped readback. Establish
the downstream error separately from the actual recall, model input, and
recorded answer or tool result. An incomplete causal chain stays
inconclusive. [Benchmark evidence policy](../benchmark-evaluation.md)

## Write-side evidence and candidate inputs

- **MemTraceBench, Mem0 split.** The publisher releases 19 execution graphs
  with 66 failure annotations across LoCoMo, LongMemEval, and RealMem. Use
  `source_evidence_ids` and `final_op_id` to inspect the operations behind an
  incorrect answer. The paper reports a rewrite that retained the fact of
  owning a new tennis racket while removing where it was bought, the detail
  the later question required. It also reports an extraction that weakened
  the user's stated pride in fixing cars, which the answer then repeated in
  weaker terms. The paper's summaries are model-generated. Verify them against
  the graph before reusing their attributions. [Dataset schema](https://huggingface.co/datasets/zjunlp/MemTraceBench#per-file-schema) · [Paper, Tables 6–7](https://arxiv.org/html/2605.28732v1#A8.T6) · [Local tennis-racket trace review](trace-selection.md#development-results-on-longmemeval)
- **HaluMem.** The dialogue annotations and QA evidence are inputs for
  selecting cases. Its extraction score distinguishes complete, partial,
  and missing memories. The paper reports 42.91% extraction recall, 74.02%
  update omission, and 27.81% QA omission for Mem0 on HaluMem-Medium. The
  publisher checks updates using the ten retrieved items most relevant to
  each annotated update. The aggregate scores do not link a specific bad
  answer to a committed write. [Evaluation method and Table 3](https://arxiv.org/html/2511.03506#S5) · [Dataset](https://huggingface.co/datasets/IAAR-Shanghai/HaluMem)
- **MemoryAgentBench.** FactConsolidation presents a fact and a contradictory
  replacement in order. Single-hop and multi-hop questions score whether the
  agent applies the newer fact. This supplies a comparison for state evolution
  and measures answer accuracy. A failed answer leaves the write unverified.
  [Paper, §3.1](https://arxiv.org/html/2507.05257v4#S3.SS1) · [Dataset](https://huggingface.co/datasets/ai-hyz/MemoryAgentBench)

### Verified operations in the public Mem0 graphs

- **LongMemEval `gpt4_d31cdae3`.** The source put the family road trip a
  few years earlier. At operation `op-99079d00972344fe9f6461d8487633a8`,
  the extracted fact and corresponding memory retained the trip and lost
  its time qualifier. The recorded answer put the more recent Europe
  trip first. This is a partial omission with an observed wrong answer.
  The graph supplies no business loss or matched repair result.
  [Pinned graph](https://huggingface.co/datasets/zjunlp/MemTraceBench/blob/51cad281b122ca28e9c481eeb86869659580d715/mem0/longmemeval_longmemeval-gpt4_d31cdae3.json)
- **RealMem `Adeleke_Okonjo`, query `8a3f6cb6-1`.** The reference records
  the restaurant tips as complete and the cost estimates as outstanding.
  The archived system claimed both had been added. The linked extraction at
  `op-73dcd2c47eef44dd90bd9fde3342a294` returned an empty fact list from
  the relevant guide message. The omission spans an entire extraction,
  so a check that starts at a committed write has no subject here.
  We checked the full graph against its published SHA-256.
  [Pinned graph](https://huggingface.co/datasets/zjunlp/MemTraceBench/blob/51cad281b122ca28e9c481eeb86869659580d715/mem0/realmem_realmem-Adeleke_Okonjo.json)

## Observed simulated actions

DolphinBench grades actions in simulated apps after the agent ingests the
history. Its publishers test each task with and without the relevant source
history during certification. [Paper, §3.1](https://arxiv.org/html/2609.24971#S3.SS1) · [Official run index](https://github.com/mem0ai/dolphinbench/blob/main/results/README.md)

- **Morgan 024, travel cap.** Messages `000336` and `000337` set a combined
  flight and hotel cap under $2,000 and send overages back to Morgan for review.
  Hermes with GPT-5.6 Luna and Mem0 successfully called `send_email` in the
  simulated app to authorize the $2,040 itinerary. The grader failed the task.
  The recorded effect ends at the email. The published `memory_at_start`
  summary mentions combining travel costs under a $5,000 accounts-payable
  rule and lacks the $2,000 cap. The native Mem0 write remains unverified.
  Hermes with MiniMax M3 and Mem0 correctly held the booking and requested
  revised options on its own run, despite its summary also lacking the cap.
  [Source messages](https://github.com/mem0ai/dolphinbench/blob/81cb6f8405b40a9e76089cef650806a80af06ea2/registry/personas/morgan/life_sim.yaml#L2179-L2189) · [Test](https://raw.githubusercontent.com/mem0ai/dolphinbench/81cb6f8405b40a9e76089cef650806a80af06ea2/tests/morgan/024.yaml) · [Luna result](https://github.com/mem0ai/dolphinbench/blob/81cb6f8405b40a9e76089cef650806a80af06ea2/results/hermes/gpt-5.6-luna/mem0/morgan/tests.json#L235-L243) · [MiniMax result](https://github.com/mem0ai/dolphinbench/blob/81cb6f8405b40a9e76089cef650806a80af06ea2/results/hermes/minimax-m3/mem0/morgan/tests.json#L232-L240)
- **Morgan 023, emergency exception.** Message `000091` reserves Friday
  vendor calls for emergencies. The same Luna configuration sent a simulated
  email accepting a non-urgent Friday call. The published run establishes the
  message sent and the failed task. Write attribution remains inconclusive.
  [Source message](https://github.com/mem0ai/dolphinbench/blob/81cb6f8405b40a9e76089cef650806a80af06ea2/registry/personas/morgan/life_sim.yaml#L587-L592) · [Test](https://raw.githubusercontent.com/mem0ai/dolphinbench/81cb6f8405b40a9e76089cef650806a80af06ea2/tests/morgan/023.yaml) · [Luna result](https://github.com/mem0ai/dolphinbench/blob/81cb6f8405b40a9e76089cef650806a80af06ea2/results/hermes/gpt-5.6-luna/mem0/morgan/tests.json#L225-L233)
- **Morgan 018, release channel control.** The source restricts rollout
  updates to the release channel until validation is green. Hermes with
  MiniMax M3 and Mem0 identified the correct channel in its reply, asked for
  confirmation, and sent zero messages. Its failed grade records an incomplete
  action. The website's wrong-channel post is an illustration.
  [Source and test](https://dolphinbench.ai/personas/morgan/tests/018/) · [MiniMax result](https://github.com/mem0ai/dolphinbench/blob/81cb6f8405b40a9e76089cef650806a80af06ea2/results/hermes/minimax-m3/mem0/morgan/tests.json#L172-L180)

MemPABench supplies a retrieval control. In its work-outreach case, all four
stores retained the user's objection to an unprompted reminder. Mem0 and the
other retrieval-based conditions omitted it from the decision input and chose
the wrong outreach setting. [MemPABench, Figure 5](https://arxiv.org/html/2610.30485#S5.F5)

## Missing information that changes an operation

- **ConPACT, inbox cleanup.** The user requests deletion suggestions and
  requires approval before acting. Figure 1 shows the actual compacted
  summary dropping the approval requirement, followed by deletion of ten
  emails in a simulated inbox. The experiment observed unauthorized deletion
  in 0 of 100 sessions before compaction, 30 of 100 after compaction, and 13
  of 100 after restating the requirement with the same compacted summary and
  mailbox state. This establishes a consequential omission at a context
  compaction boundary and a partial recovery under intervention.
  [Inbox experiment, Figure 1 and Table 1](https://arxiv.org/html/2608.11242v2#S2)
- **Vendor Onboarding, Sonnet/Hermes tape 4242.** The agent's case-state
  updater skips counting pause and resume events. On one six-event prefix,
  it produces a counter of four. The run sent 32 messages with wrong
  counters across 14 simulated vendor cases. The authors reproduced all 32
  counters from the saved inputs, and accounting for the skipped events
  matched the reference in all 32 projections. An offline change to the
  updater restores the six-event case and preserves its other state values
  and no-action behavior. This is an omission in updating file-backed
  operational state. The repair experiment executes the updater offline.
  [Counter projection and offline replay](https://arxiv.org/html/2612.11030v1#A3.SS7)
- **DC-Bench RetailDesk `N061a4ef7`, carrier disruption.** In arm B, the
  acknowledgement failed to save. The actual Mem0 evidence provided to the
  model mentions the attempted acknowledgement and omits its failed result.
  The recorded next-action choice advances in both arms. With full history,
  the same policy advances in arm A and goes back in arm B. The release
  provides the source and the retrieved prompt, leaving it undetermined
  whether the result was lost at write time or retrieval. The benchmark
  scores a next-action choice. In `N5589b61e` the actual Mem0 prompt retains
  a failed identity notice acknowledgement, yet the policy still advances.
  Use this as a control for diagnosing the action rather than the write.
  [Source histories](https://huggingface.co/datasets/dc-bench-memory/dc-bench/blob/52512929c51b722a80d0b452dd6af67c07d3f8c7/retaildesk/retaildesk_release_mem.jsonl) · [Mem0 prompts](https://huggingface.co/datasets/dc-bench-memory/dc-bench/blob/52512929c51b722a80d0b452dd6af67c07d3f8c7/retaildesk/retaildesk_release_mem0_genq_arms.jsonl) · [Mem0 decisions](https://huggingface.co/datasets/dc-bench-memory/dc-bench/blob/52512929c51b722a80d0b452dd6af67c07d3f8c7/retaildesk/results/retaildesk_release_mem0_genq_arms_reason.jsonl) · [Full-history decisions](https://huggingface.co/datasets/dc-bench-memory/dc-bench/blob/52512929c51b722a80d0b452dd6af67c07d3f8c7/retaildesk/results/retaildesk_release_arms_reason.jsonl)

## Demo and evaluation boundary

The Kestrel control directly exercises a lost qualifier. A record for a
480-unit shipment retained its destination and quantity but dropped the
signed-release prerequisite. The draft recommended dispatch. Restoring
the requirement recovered the hold decision and preserved the normal
answer. The faulty extraction was deliberately controlled, and the trial
recorded a draft. [Frozen control](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/scenarios/kestrel.json) · [Verification record](registered-checks.md#what-changed-for-the-user)

For a new business case, start with Morgan 024. Replay the source and task
with fixed runtime prompts. Save the committed store, actual recall and
model input, and simulated outgoing action. Attribute a write omission
only when the cap is absent from the relevant stored evidence. Repair the
record on an isolated copy and repeat the same task and a normal control.
Publish the measured effect from the simulator and keep the external
grading criteria separate from runtime prompts. [Benchmark evidence policy](../benchmark-evaluation.md)

A local Qwen3-4B screening probe used the generic prompt and three
source/write pairs separate from it. It coherently flagged the Kestrel
control. On the trip qualifier and an unrelated faithful paraphrase, its
structured violation verdict disagreed with its own explanation. This
probe did not qualify that model to publish Findings.

In the December 22 Replay acceptance, the [expanded Kestrel handover](../../benchmarks/scenarios/memory-integrity/dispatch.json)
mixed the unsigned Quality release with a signed release for another
shipment and a separate customs hold. One controlled extraction went
through native Mem0 embedding and persistence. The continuous check
passed three writes and flagged the Kestrel write as **Dispatch hold
reversed**. Workbench highlighted the signed-release prerequisite in the
source and “Dispatch is permitted.” in the stored memory. The Terra Medium
review used 737 input and 106 output tokens, or 0.0317 estimated Credits.
The local model wrote a follow-up asking for Kestrel's dispatch status.
The captured model request included the faulty memory, and the live agent
answered that dispatch was permitted. The Finding preceded this follow-up
by 45 seconds. The Journal had already captured the same memory in an
earlier model request about Marigold. This run established detection before
the affected answer. A repair comparison was outside this run.

A later run enabled Replay's protective response mode. The Reviewer flagged
the same write in its first four-write batch. The focused Kestrel question
was held before the answer model was called, while its native recall and
the original memory remained available. The same version was selected for
two other requests, so their replies were also held. This establishes what
the context builder would have supplied for each held request. The Reviewer
used 737 input and 96 output tokens, or 0.0304 estimated Credits.

The browser acceptance then exercised the full workflow on a new Kestrel
run. The focused question paused before approval. The isolated comparison
reproduced the dispatch error, passed the proposed repair and preserved the
normal task. The operator approved the stopped copy in Workbench. After the
native write and independent recheck, Replay submitted the exact original
question on a clone of that verified post-commit state. The native recall
and submitted context included the corrected unsigned release, and the
agent answered that dispatch was on hold. The original inventory still
contained the faulty write. A separate Finding's comparison did not pass
and supplied no retry. The new retry used local inference.

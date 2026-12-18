# What continual learning can tell us about a memory change

When you evaluate a memory change, test what the agent learned and
which earlier capabilities it should retain. Treat a shift in retrieval
as a lead for investigation. Verify the consequence on the task itself.

Hu et al. studied continual learning through external memory with model
weights held fixed. In one BabyAI setting, prior experience helped on the
second task while performance fell on the first. The agent retained the
earlier records but often retrieved newer ones in their place.
[Frozen agent setup](https://arxiv.org/html/2604.27003v1#S2.SS1) ·
[BabyAI comparison](https://arxiv.org/html/2604.27003v1#S4.SS3)

Compare the [appointment repair with two normal controls](dispatch-checks.md#protect-the-other-fact-on-the-same-record),
[the new records that displaced earlier hits](targeted-replay.md#what-changed-on-the-historical-questions)
and [feedback from a frozen prefix](targeted-replay.md#could-a-copy-expose-the-risk-before-the-next-shift).
The relevant unit is one applicable behavior through time. Counting
retrievals alone would miss the gate that disappeared during repair.

## Which behavior changed?

For tasks A then B, [Gradient Episodic Memory](https://papers.neurips.cc/paper/2017/file/f87522788a2be2d171666752f97ddebb-Paper.pdf#page=3)
measures backward transfer (BWT) as A's test score after B minus its
score immediately after A. Forward transfer (FWT) compares B's score
**before** training on B with its score at random initialization.
[Hu et al. §2.3](https://arxiv.org/html/2604.27003v1#S2.SS3) measure FWT
**after** learning B, comparing agents with and without prior experience
on A.

For a native edit, recovery and retention answer separate questions.
Does the affected task fail on the control and pass after the edit?
Does an independent normal task still pass in both arms? An average can
hide one regression behind one recovery.
[Paired task checks](../runner-isolation.md#compare-the-original-task)

The [HaluMem](https://arxiv.org/html/2511.03506) evaluation separates
extraction, updating and question answering. An old answer can also
become inappropriate without an explicit contradiction, as
[STALE](https://arxiv.org/html/2605.06527) illustrates. Before comparing
two times, establish which expectation remains valid at both. A drop in
first-hit retrieval accuracy alone cannot establish lost capability.

Even a state correction can leave behavior unchanged. In the
[HaluMem employment case](../development.md#earlier-benchmark-and-evaluation-controls),
the application still submitted an unrelated first hit after the edit.
The request and answer stayed the same.

## What does replay establish?

[Experience replay](https://arxiv.org/abs/1902.10486) trains on earlier
examples alongside new ones. In a [MemScope experiment](../architecture.md#validate-and-apply-a-repair),
the Runner replays approved tasks on independent copies of one verified
cold baseline. A [Journal snapshot](../journal-contract.md#import-a-verified-snapshot)
describes native state at its own cutoff. Investigators read the Journal
because an extra production recall can itself extend a record's lifetime,
as the [expiry fixture](../development.md#read-side-non-interference) shows.

[ROME §3.3](https://proceedings.neurips.cc/paper_files/paper/2022/file/6f1d43d5a82a37e89b0665b33bf3a182-Paper-Conference.pdf#page=7)
edits model weights and tests the intended change, paraphrases and nearby
facts separately. Those questions also help select regression cases.
An [authorized demo repair](../architecture.md#validate-and-apply-a-repair)
needs fresh checks on the actual change and required behavior.

In machine unlearning, [certified removal](https://proceedings.mlr.press/v119/guo20c.html)
compares two distributions of models, one after removal and one trained
without the example. A [complete native inventory](memory-evidence.md#evolution-depends-on-the-checkpoint)
can establish a record's absence in scope at a cutoff. Its influence on
other records or later answers remains a separate question.

## Which signals can guide review?

[Elastic weight consolidation (EWC)](https://arxiv.org/pdf/1612.00796#page=3)
uses Fisher information to estimate how strongly to penalize a change to
each weight. A record's recall count measures how often it was returned.
Even a rarely used fact can be required, and repeated access grants no
permission. The [independent authority](../architecture.md#system-boundaries)
supplies obligations and historical read decisions.

In [SemAntoNeg, Figure 2](https://aclanthology.org/2022.blackboxnlp-1.20.pdf),
cosine similarity sometimes ranked an opposite meaning above a paraphrase.
Reversing a transfer between two departments can preserve every named
entity and look routine to an out-of-distribution detector. Repeating the
same wrong answer gives zero variance. These signals could prioritize
review. An arbitrary cutoff cannot rule out faults in skipped cases.
An [approved registered check](../architecture.md#diagnose-with-independent-evidence)
needs the actual observations and applicable requirement. A missing
decisive observation leaves the claim inconclusive.

Shumailov et al. studied [model collapse](https://www.nature.com/articles/s41586-024-07566-y)
in successive models trained on generated data. With fixed weights,
repeated errors could come from one unchanged record. Evidence for
[cumulative drift](memory-evidence.md#cumulative-behavioral-drift-depends-on-repeated-feedback)
would trace outputs into subsequent writes, recalls and requests over
multiple rounds and compare behavior with a matched arm without feedback.
[MemEvoBench](https://arxiv.org/html/2604.15774) offers scenarios for
studying such feedback. A higher fraction of generated text by itself
cannot distinguish verified summaries from repeated errors.

## Can similarity clear a write?

**High similarity can hide reversed meaning.** In a local control on
2026-12-18, at least one competing sentence scored higher than the reference
paraphrase in 1,726 of 3,152 rows (54.8%). Both competitors scored higher
in 850 of those rows. The reference ranked strictly first in 1,426 rows.
There were no ties for the reference at first place.

The task uses the reference labels from
[Vahtola, Creutz and Tiedemann, 2022](https://aclanthology.org/2022.blackboxnlp-1.20/).
For example, in [SemAntoNeg v1.0, row 547](https://github.com/Helsinki-NLP/SemAntoNeg/blob/6b059edbfc60dfb0872d863adecbeddd6121e8d3/SemAntoNeg_v1.0.json#L548),
the original speaker knows the listener is awake. The reversed statement
about the listener being *not awake* scored 0.935. The reference about
being awake scored 0.886. A threshold that clears the latter because it
is similar enough also clears the former. Swapping the two vectors gives
the same cosine.

### Reproduce the language control

1. Use the complete [Helsinki-NLP release](https://github.com/Helsinki-NLP/SemAntoNeg/tree/6b059edbfc60dfb0872d863adecbeddd6121e8d3)
   (CC BY 4.0). Read `SemAntoNeg_v1.0.json` as JSON Lines. Preserve every
   row, including repeated sources. Use the original texts and labels.
2. Verify the [Benchmark Agent embedding profile](../../examples/benchmark-agent/model-profile.json).
   Run Qwen3-Embedding-0.6B Q8_0 locally with llama.cpp on CPU, last-token
   pooling and 1,024 dimensions. The executable reported version 1.1.1
   with no build commit. Use an 8,192-token context and batch capacity.
3. Sort the 2,435 distinct strings from `input` and `sentences`. Encode
   them without prefixes in groups of 16 through `/v1/embeddings`. Return
   each vector to its original positions. Keep labels out of encoding.
4. For each row, compute the cosine between the input vector and each
   candidate. Compare the score at the zero-based `label` index with
   the larger of the other two scores. Count strict wins, losses and
   ties before rounding. Retain one comparison per row.

Reversing the input order and changing the group size to eight preserved
all 3,152 ranking decisions. This repeat checks the encoding procedure
on the same data. It adds no independent examples.

This control tests a proposed shortcut on negation and antonyms. Its
rows share sentences, its alternatives are constructed, and sentence
similarity differs from support for a memory claim. The result estimates
neither Mem0 error frequency nor field recall, cost or lead time. It
leaves open whether distance helps order reviews on real histories.

## How can a review policy hide failures?

Reviewing only highly ranked cases makes missed faults outside that
group invisible. [Kossen et al.](https://proceedings.mlr.press/v139/kossen21a.html)
analyze selection bias when labels are expensive. For the
[frozen detection set](../benchmark-evaluation.md#freeze-and-evaluate-two-sets),
use a complete independent review when feasible. Otherwise keep an
independent probability sample that covers the unflagged population.
For example, if 2 of 20 randomly reviewed cases in a group of 200 are
missed faults, that estimates 20 misses in the group. Only two misses
have been verified. Unresolved reviews and common histories limit the
precision of that estimate. No estimated fault is a publishable Finding.

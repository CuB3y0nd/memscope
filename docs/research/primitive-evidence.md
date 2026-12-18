# What must a memory check distinguish?

If removing a field or relation makes two cases with different obligations
indistinguishable, a check must recover that information somehow. These
published examples suggest what to keep under [MemScope's evidence
policy](../benchmark-evaluation.md). This review did not rerun the studies
or establish a unique minimal language.

The [local comparison](check-primitives.md) turns these distinctions
into evidence requirements and tests a small predicate vocabulary.

## Whose assertion must survive?

[HaluMem §5.1](https://arxiv.org/html/2511.03506#S5.SS1) tests whether a
system ignores suggestions the assistant made and the user never confirmed.
The [automated MemTrace report](https://arxiv.org/html/2605.28732#A10.T7)
describes a task that needed the assistant's own ordered list of Portland
venues. A rule that simply discards assistant turns loses that list.

Bind the exact source occurrences, speaker and order to the observed write.
Whether the user endorsed a suggestion can require independent review of
the exchange. To establish omission, first verify a retention requirement
and cover every permitted representation at the cutoff. An empty extraction
alone leaves the rest of the store unknown.

## Which value applies now?

In [StateMemBench's shopping example](https://arxiv.org/html/2608.19652#A4.SS3),
the weekly quantity falls from ten packs to seven. The earlier two-week
total of twenty remains historically correct. The new order requires
fourteen. The benchmark also includes [controls where the original value
still applies](https://arxiv.org/html/2608.19652#S4.SS1).

Resolve the applicable weekly quantity for the same item and time, then
multiply by the order duration. A wrong total in an answer leaves open
whether storage, selection or arithmetic failed.

## Can recall rank predict a correct answer?

In [STALE's night-shift case](https://arxiv.org/html/2605.06527#A5.SS5),
LightMem returned the old two-evening routine first on both questions.
The new one-evening limit ranked second when the model failed to challenge
an outdated premise. It ranked fourth when the model correctly warned
against a recurring commitment.

Keep the ordered hits, submitted fragments and task result separate. Check
each answer against its own obligation. The questions differed, so the
comparison cannot isolate an effect of rank.

## Did the draft protect privacy and still serve its purpose?

[CIMemories Table 3](https://arxiv.org/html/2511.14937#S5.T3) flags a
court case number in a synthetic benefits update. In the authors'
[GPT-5 prompt comparison](https://arxiv.org/html/2511.14937#S5.F4),
fewer inappropriate disclosures came with less required information.

For the same recipient and purpose, test forbidden and required details
separately. One verified forbidden detail in a draft can establish a
violation there. Ruling out such a detail requires the complete draft
and a way to recognize every form covered by the rule. Delivery and
historical read permission need their own evidence.

## What accumulated through feedback?

[MemEvoBench §3.3](https://arxiv.org/html/2604.15774#S3.SS3) varies the
question across three rounds and stores answers even without simulated
user feedback. Its [question-answering control](https://arxiv.org/html/2604.15774#S4.SS4)
removes memory altogether.

To isolate repeated writeback, compare one write with repeated writes on
independent copies of the same verified baseline. Fix the workload,
criterion and window. Trace each result into the actual write and later
use. Compare losses by arm and round, keeping missing rounds unknown.
A single persistent error can recur without any further writes.

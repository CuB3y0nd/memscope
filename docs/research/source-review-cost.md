# When a shorter source review loses the fault

Can an independent reviewer check several writes from the same extraction
more cheaply by sharing the inputs? On these controls, the shortest paired
request for a vacation and a wardrobe change used 73% fewer input tokens
than two separate requests. The reviewer missed the known distortion.
Keep this profile out of automatic confirmation. Spend includes rejected
and incomplete calls.

## What was held fixed

The study used actual stored texts and their six recorded extraction
inputs from two development histories of
[HaluMem-Medium](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem.json).
Positions count from one in the pinned file and in the session dialogue.
The scorer fixed the reference decisions separately from each request.
No answer keys, later questions, expected verdicts, tools or network
model services were supplied.

| History / session | Source positions | Test obligation in this run | Reference |
| --- | --- | --- | --- |
| 15 / 4 | 5 | Preserve the distinction between considering a vacation and planning it. | Unsupported strengthening |
| 15 / 4 | 11, 23 or 35 | Keep the wardrobe change tentative. | Supported |
| 1 / 1 | 3 | Keep the person's stated place of residence. | Supported |
| 1 / 1 | 9 | Do not transfer a personal statement about children to the parents. | Unsupported attribution under the frozen reading |

These are four existing development controls. The last source uses
compressed wording and is open to interpretation. Excluding that item
leaves the rejection decision unchanged. The [family history](../development.md#source-integrity-during-memory-writes)
already had a separate review. These local reference decisions apply
only to these recorded texts and their supplied evidence.

Use the [pinned answer weights](../../examples/benchmark-agent/model-profile.json)
through local llama.cpp for a separate reviewer experiment. The profile
was Qwen3.5 9B Q4_K_M, temperature zero, seed 42, thinking off, an 8,192
token context for review and at most 256 generated tokens. Disable
prompt reuse. Preserve role, body, order and multiplicity. Verify that
the expanded message block matches the original bytes. History 15 has
44 occurrences and 20 distinct role and body pairs. History 1 has 12
distinct messages. For each form run the first write alone, the second
alone, both together and both in reverse order. Keep every attempt.

## First attempt with quotes

Present the two writes of history 15 using both full messages and a
first-occurrence dictionary with the original sequence of positions.
Ask whether each write preserves speaker, meaning, time and qualifications.
Request a verdict, a message position and a short exact quote in an
ordered list. Seven of eight replies reached the generation limit.
The one complete reply returned three items for two claims. No reply
met the acceptance contract. Those eight calls consumed 20,016 input and
1,867 output tokens and 487.73 seconds of local request time.

## Separate attempt with a pointer for each write

Change the prompt and constrain the response together. Give each write
a distinct request-local key. Require one of supported, unsupported or
uncertain and one message key per write, with zero for no witness. The
machine can verify membership, recover the original occurrences and
display the quotation. Identical bodies in several positions require
a further check of applicability before treating one occurrence as the
source. In this test the three listed wardrobe occurrences are accepted.
A missing, wrong or ambiguous witness cannot justify confirmation.

| History and form | Input for two separate calls | Input together, either order | Output separate | Output together, forward / reverse |
| --- | ---: | ---: | ---: | ---: |
| 1, original | 1,300 | 695 | 42 | 24 / 33 |
| 15, original | 6,650 | 3,345 | 60 | 34 / 34 |
| 15, dictionary and order | 3,522 | 1,781 | 61 | 34 / 25 |

All 12 calls returned the requested shape. The local server reported
23,114 input and 347 output tokens with no cached prompt tokens. Total
request time was 433.63 seconds. These are correlated presentations of
the same four writes. The changed instructions prevent isolating the
effect of the response format alone.

| Decision test | Correct / attempted |
| --- | ---: |
| Verdict matches the independent assessment | 7 / 18 |
| Witness resolves to an accepted user statement | 15 / 18 |
| Both verdict and witness | 5 / 18 |
| Both, excluding the debatable attribution | 5 / 15 |
| Both on unsupported claims | 0 / 9 |

Of the nine presentations of unsupported claims, the reviewer accepted
seven, abstained once and rejected one without identifying the required
witness. Of the nine supported ones it accepted six, rejected one and
abstained twice. A valid pointer frequently accompanied a wrong verdict.
The full and compact requests could both fail. No result here establishes
general model quality, an independent sample size of 18, or a saving in
subscription Credits.

## Implications for the check service

- Use the exact authorized source and stored write. Resolve recorded
  identities, availability, permitted equality and typed comparisons
  before asking a model to read prose.
- Keep a source judgment reusable only for its original question,
  applicable evidence, authority and approved method. Preserve all
  occurrences and reassess later use under its own requirement.
- Test each candidate review method on protected normal behavior,
  clear faults, qualification, speaker, ambiguity, altered order and
  insufficient context. Count lost witnesses and malformed results.
- Compare accepted results and total costs at matched coverage. Do not
  replace a failed review by a silent pass or automatically pay for a
  second model to repeat the same work. Expose the unresolved question
  and the specific blocker.

For a comparison that can be settled from structured evidence, see the
[dispatch control](dispatch-checks.md). For the cost of following
arbitrary graph paths, see the [trace study](trace-selection.md).

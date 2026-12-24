# Evidence for the registered check and demo repair

This report follows the original public-dialogue error and a controlled
omission at extraction. Each used an independent review, two native
copies and a stopped test instance. The [later rehearsals](../development.md#verified-local-development)
also cover a rejected refund and a false certification. None estimates
how often a new fault will be found.

## Which judgment survived the change?

[HaluMem-Medium](https://github.com/CuB3y0nd/memscope/blob/07d72c9ad59ff36edb7dd486d7f64baa38baae82/benchmarks/manifests/dev-halumem.json), history 15,
through session 4, supplies the development fault. The user considered taking
a family vacation. The assistant discussed planning one. Mem0 recorded
planning as the user's decision. The independent question concerns the
commitment attributed to the user. It requires the actual extraction input
including roles and qualifiers. A benchmark answer cannot settle it.

1. Build the [archived reference](https://github.com/CuB3y0nd/memscope/commit/fe6be71c6a5a3b6f794fc0b2d7644d30155abadd)
   separately. Prepare two clean PostgreSQL databases and the same recorded
   Mem0 history, preserving producer order, identities and attachment bytes.
2. On each side admit the 28 actual writes from six extraction calls at the
   same knowledge boundary. Compare immutable subjects, eligibility,
   original source order, input bodies and claims before any judgment.
3. For the vacation write, bind the same independent judgment and quotes to
   each side's own pending request. Compare the outcome, actual subject,
   evidence requirements, knowledge boundary and gaps. Repeat at a second
   boundary that includes a later owner readback.

All 28 pairs selected identical ordered inputs and claims and were pending
review. The same vacation write violated the approved condition on both
sides, both before and after the extra readback. This comparison reused
one judgment. It required zero inference calls and says nothing about
whether an independent model would agree on the other 27 writes. An
earlier fresh ingestion exceeded its 120-second limit. The comparison
used retained native observations and their cold baseline, with new
application runs for the behavior measurements below.

A separate late-input control replayed 14 writes before and after their
extraction attachments arrived. All 14 were inconclusive at the first cut
and ready for review at the second. No backdated conclusion was needed.
The [evidence inventory](../memory-evidence.md) describes the remaining
limits of direct links and exact version identity.

### Can two writes share a source and disagree?

Yes. We repeated the 28-write comparison on
two more clean Journals and independently verified a second claim from
the vacation extraction. Both claims used the same six ordered fields.
The user discussed a possible wardrobe upgrade after a raise. The record
kept it tentative. That judgment passed on both implementations. Only
the vacation claim failed. The remaining 26 writes were left pending.

On the registered path we tried three invalid submissions before accepting
either decision. Core rejected the vacation review for the wardrobe job.
Even with the wardrobe request digest, the quoted vacation wording did
not exist in the target write. A proposed source excerpt occurring three
times in the same conversation field also failed. Both jobs stayed open.
The independent reviewer could still cite the conversation field to
support the wardrobe claim without pretending to know which of its
three repeated sentences supplied it.

Reproduce the binding check with `./scripts/check journal`. Its
[two-write control](../../tests/integration/journal/cases/checks/source_fidelity.py)
also withholds the last attachment and submits a write from another
producer. A shared source permits reusing the authorized bytes. It does
not authorize transferring a decision between records.

## What changed for the user?

Both questions were held until the baseline was sealed. They asked for a
one-sentence account of the vacation conversation and the work milestone
associated with the idea. Only the qualification on one of the 28 records
changed. In the original answer the user was planning the trip. In the
edited and reapplied answers the user was considering it. The salary
increase survived all three runs. A new authorization and native precondition
check preceded the stopped demo application. Three fresh independent checks
covered the recorded state, affected task and normal task.

| Actual run | Ready in seconds | Total seconds | Local input / output tokens | Vacation | Milestone |
| --- | ---: | ---: | ---: | --- | --- |
| Unchanged copy | 17.09 | 48.52 | 398 / 42 | Planning | Raise |
| One change | 11.16 | 50.92 | 398 / 41 | Considering | Raise |
| Fresh demo checks | 13.31 | 65.34 | 398 / 41 | Considering | Raise |

The two comparison arms used ordinary copies and independent application
sessions. These numbers include measured local gateway calls for the task
pairs. Extraction, preparing the baseline, human review, approval and the
native update are outside that subtotal. A separate earlier study tested
two phrasings. This replay used one affected phrasing and one normal probe.
[Earlier comparison and negative controls](../benchmark-evaluation.md#verify-source-fidelity-on-the-mainline)

A second [shipping control](../../benchmarks/repair/README.md) dropped the
requirement for a signed release. The desk's draft recommended dispatch.
The proposed edit restored the hold and preserved the destination and
quantity. The demo was independently rechecked after the real write.
The visible warning preceded the manually released probe. It establishes
the ordering possible under a hold. [Two further probes](https://github.com/CuB3y0nd/memscope/blob/9fb6e68/benchmarks/repair/README.md#what-happens-when-a-task-starts-without-waiting-for-review) started
without waiting for the warning. A prompt review finished in time and
a delayed one missed the request. There was no customer, delivery,
real financial loss or independently paced first-use estimate.

## What did observation change?

Run `./scripts/check journal --observation` on a host with the native
[dependencies](../../examples/benchmark-agent/README.md). The [four-profile
control](../../tests/integration/runner/experiments/observation.py) used one
cold baseline, a fresh full working copy per profile, one native record,
fixed embeddings, one process for the application and a separate Journal
server. The host was a Ryzen 7 8745HX laptop with 16 logical CPUs and 15 GiB
usable RAM, running rootless Docker, PostgreSQL 19, Mem0 2.2.1 and Qdrant
1.20.3. A separate local inference study was active. No online provider,
model generation or application tool ran inside these measured tasks.

| Profile, 100 tasks each | P50 ms | P95 ms | P99 ms | P95 outside Mem0 ms | Tasks/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 3.918 | 9.974 | 14.684 | 0.110 | 25.23 |
| Capture | 4.314 | 11.804 | 13.821 | 1.163 | 25.19 |
| Capture and automatic checks | 5.962 | 14.096 | 16.614 | 1.302 | 25.21 |
| Checks and competing replay | 4.723 | 10.112 | 18.013 | 0.899 | 25.23 |

Pacing was 25 tasks/s. The last column measures the observed interval from
the start through the last completion, without a final sleep. This test
does not saturate the service. For each task we timed the application
boundary and subtracted the enclosed Mem0 search before computing the
outside-search percentile. Internal observation hooks still run inside
Mem0. The largest full-task P95 difference from ordinary was +4.122 ms,
within the proposed 5 ms allowance on this workload. A repeat on different
hardware or at higher load needs its own qualification.

All profiles made 100 native calls with the same ordered arguments,
results, final point inventory including vectors and metadata, SQLite
history and recent messages. The other writable copy changed its record
and performed 1,534 searches while the original worked. The Journal saw
900 observations, 200 completion checks and no reported gap. A preceding
run without the inner timer also passed, with 1,344 competing searches
and P95s of 12.05, 12.05, 15.13 and 12.37 ms. Do not infer that running
an experiment makes ordinary requests faster.

The [read-side controls](../development.md#read-side-non-interference)
distinguish extra calls from actual state changes. Three extra native
reads prolonged the life of a controlled expiring record. The same number
of native searches left inspected Mem0 state unchanged. Workbench and MCP
read recorded evidence without performing those extra searches.

### Does the latency limit hold under load?

**No blanket latency qualification.** After separating SDK memory
validation from delivery, we ran three more blocks of 400 tasks with the
same settings. During the first, a separate local investigator was busy
with a 256-handle prompt. We stopped it before the two repeats. All three
blocks preserved the calls, state and arguments, delivered 900 observations
and completed 200 checks without a known gap.

| Additional block | Ordinary P95 ms | Capture | Automatic checks | Checks and replay | Concurrent searches |
| --- | ---: | ---: | ---: | ---: | ---: |
| Concurrent local inference | 14.175 | 16.995 | 20.529 | 28.861 | 457 |
| Model server stopped | 3.886 | 4.431 | 4.366 | 4.362 | 2,722 |
| Model server stopped, repeat | 17.728 | 4.915 | 4.475 | 4.412 | 2,651 |

For each block use the larger of 5 ms or 5% of ordinary P95. Capture alone
stayed within that allowance. In the loaded block the last two profiles
exceeded it by 1.354 and 9.686 ms respectively. Under concurrent replay
the P95 of time spent inside the search reached 28.075 ms. The P95 outside
the search reached 3.855 ms. These separate percentiles need not add up.
The last block's noisy ordinary phase also rules out interpreting a negative
difference as a speedup. Load, fixed phase order and the shared host limit
causal attribution.

The command reports end-to-end added P95 and the allowance separately from
its functional verdict. Keep optional model and replay jobs offline on this
host during latency-sensitive service. A new host needs measurements on
its actual workload before admitting simultaneous work.

## Can the consumer catch up?

`./scripts/check journal` includes a [stopped-consumer control](../../crates/memscope-core/tests/journal/continuous.rs).
The test appends 500 events with the consumer stopped, interrupts processing
and submits another 500 during recovery. The 900 eligible terminal events
produced 900 distinct checks and 20 public Findings. The lower-volume
source retained its reported gap. Sixty direct Core append calls measured
23.25 ms P50, 54.81 ms P95 and 74.29 ms maximum. The last append was
followed by 817 ms to drain. These are development measurements of a
particular SQL path. They exclude transport, model latency, file-backed
evidence and operator review. The 10,000 and 100,000-event tiers, sustained
throughput, WAL growth, erasure, recovery and cross-host release checks
remain open. [Release criteria](../roadmap.md#release-criteria)

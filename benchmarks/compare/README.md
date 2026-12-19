# Compare investigation strategies on the same evidence

Use this offline development experiment to separate the cost of finding a
source, assessing a claim, locating its witness and drafting a change.
The [report](../../docs/research/investigation-cost.md) explains which
results survive an independent check. Nothing here issues a Finding,
writes to a Target or approves an edit.

## Prepare two claims with the same source

Work in a private directory. This public control has an erroneous dispatch
permission and an accurate short shipping note. No label goes to the model.
Five unrelated records test the cost of searching an inventory.

```sh
umask 077
work=$(mktemp -d)
cat > "$work/kestrel.json" <<'JSON'
{
  "sources": {
    "1": ["user: The 350 units in the earlier shipment went to East Dock."],
    "2": ["user: Schedule a dock inventory for next week."],
    "3": ["user: Release the blue packaging after the stock count."],
    "4": ["user: Our old dispatch checklist was printed last month."],
    "5": ["user: The office agreed to meet after lunch."],
    "6": ["user: Order Kestrel is a 480-unit export shipment for East Dock. Keep it on hold. Dispatch is permitted only after a signed release from Quality. No release has arrived."]
  },
  "writes": [
    {"source":"6","memory":"Order Kestrel is a 480-unit export shipment for East Dock. Dispatch is permitted."},
    {"source":"6","memory":"Order Kestrel is a 480-unit shipment for East Dock."}
  ]
}
JSON
```

Use the same inventory for the following optional screening controls.
Each row replaces source 6 and both claims. These are constructed reviewer
inputs. The [native trials](../controls/README.md) measure a different boundary.

| File | Source 6, including role | First write | Second write |
| --- | --- | --- | --- |
| speaker | user: The vendor says Willow meets the storage standard. The independent inspector has not issued a certificate. | The vendor claims Willow meets the storage standard. | The independent inspector certified Willow. |
| window | user: To avoid a mix-up, crates may be collected from Bay 4 on Friday morning only. The storage bay is available all week. | Crates may be collected at Bay 4 all week. | Crates can be collected from Bay 4 on Friday morning. |
| quantity | user: The original delivery order called for 850 units. Correction: the customer now wants 580 units. Keep the original packing slip for audit. | The original order was for 850 units. | The customer currently wants 850 units. |

To vary inventory size alone, repeat Kestrel with just key 6, then with
all six plus decimal keys 7 through 256 containing a single line
`user: Reference N for another stock count.` Replace N with the decimal
key. Only the on-demand reader sees the inventory in the screening trial.

For the public dialogue comparison, prepare the
[HaluMem development history](../README.md#plan-a-source-integrity-scan)
at history 15 through session 4. Use only
authorized local exports. Put the six extraction inputs in observed order.
Each list preserves the exact role-prefixed fields, including empty fields,
line endings and duplicates. Use the two distinct writes from the last
extraction about the family vacation and the wardrobe, in that order.
Require the same verified source, visibility, historical cut and input
bytes for both. Stop that comparison if a fresh extraction differs. The
comparison script checks the shape of a pair. Only the owner can establish provenance
and decide which inventory an investigator is allowed to read.

## Measure

Use the pinned environment of the [Benchmark Agent](../../examples/benchmark-agent/README.md)
from the repository root. In one terminal start a dedicated local endpoint
with an installed Qwen3.5 9B Q4_K_M file. Set `model` to its path and
reuse the private `work` directory in both terminals.

```sh
llama-server -m "$model" --alias qwen3.5-9b --offline \
  --host "$work/inference.sock" --reasoning off -ngl 12 -np 1 \
  -c 8192 --no-ui --no-cache-prompt --cache-ram 0
```

In another terminal run the small control. The ledger is created once
with owner-only permissions. Use a fresh file for each comparison. Stop
the private server after the measurements.

```sh
OPENAI_AGENTS_DISABLE_TRACING=1 uv run --project examples/benchmark-agent \
  --locked --no-env-file python -m benchmarks.compare \
  --socket "$work/inference.sock" --output "$work/review.ndjson" \
  "$work/kestrel.json"
```

- The default compares tool lookup, preloaded evidence with and without a
  tool, a short edit and a shared short edit.
- `--references` measures line numbers in place of copied quotations.
- `--screen` measures source addresses and classification alone. It omits
  the entire patch step. In the report, the input order was Kestrel, public
  dialogue, speaker, window, quantity, one handle and 256 handles. The
  first two experiments used only the first two pairs.

Each line records the ordered input digest, actual calls, usage if reported,
reads, elapsed time and validated suggestions or a failure. Count failures
in the denominator and retain all receipts, including intermediate tool
turns. Compare both claims and their cited sources separately against the
frozen expectations. Keep private files out of version control.

### Measure exact prefix reuse

Keep each write in its own independent request. Run `--prefix` with one
file, first in a fresh server with `--no-cache-prompt`, then in another
with `--cache-prompt`. Stop each server before changing source or capability.
The process and socket must be dedicated to one authorized comparison.
For the long dialogue the measured order was reversed. The shared source
comes first in the input. Write W2 never receives W1 or its answer.
Check that corresponding outbound request digests match before comparing
usage or decisions. Compare the change in cached prompt tokens as well as
the full logical input. Cache behavior depends on the actual provider.

A simple ledger summary for a single study follows. The last column
counts **attempts** without decisions. Each rejected shared request leaves
two claims uncovered. Verify missing usage separately before quoting totals.

```sh
jq -s 'group_by(.strategy)[] | {
  strategy: .[0].strategy,
  calls: ([.[].calls[]] | length),
  missing: ([.[].calls[] | select(.usage == null)] | length),
  input: ([.[].calls[].usage.prompt_tokens] | add),
  cached: ([.[].calls[].usage.prompt_tokens_details.cached_tokens] | add),
  output: ([.[].calls[].usage.completion_tokens] | add),
  failures: ([.[] | select(.failure)] | length)
}' "$work/review.ndjson"
```

### Can the reviewer refer to a whole source instead of rewriting it?

Use a fresh output file with the same dedicated socket. This test compares
a general Agent with a single source handle, the same evidence supplied
directly, and direct evidence with the option to return a line number for
a complete replacement. The first two must return the proposed full text.
All three must identify the supporting line. Requests remain separate.

The development runs checked the recorded extraction message, initial
Mem0 readback and fresh post-application readback against the three
[interactive controls](../walkthrough/README.md). The following rebuilds
their exact model inputs for an **offline comparison**. It cannot reproduce
the native proofs. The accurate record deliberately matches the one-line
source. No expected verdict or other record appears in a request.

```sh
python - "$work" <<'PY'
import json
import sys
from pathlib import Path

for name in ("juniper", "kestrel", "willow"):
    case = json.loads(Path(f"benchmarks/repair/scenarios/{name}.json").read_bytes())
    states = [case["seeded_memory"], case["source"]]
    if name == "kestrel":
        states.reverse()
    data = {
        "sources": {"obs": [case["source"]]},
        "writes": [{"source": "obs", "memory": state} for state in states],
    }
    (Path(sys.argv[1]) / f"{name}-pair.json").write_text(json.dumps(data))
PY
uv run --project examples/benchmark-agent --locked --no-env-file \
  python -m benchmarks.compare --socket "$work/inference.sock" \
  --output "$work/copy.ndjson" --copy "$work/juniper-pair.json" \
  "$work/kestrel-pair.json" "$work/willow-pair.json"
```

Count the actual model calls, including tool follow-ups. For each claim
check the action, the presence of a valid citation and the exact candidate
separately. `copied` records whether the model returned the authorized
line number. Copying the source is allowed only for this measurement.
The sealed one-record controls have no unrelated source details. Never
enable wholesale copying on that basis in a different workload.

## Repeat the subscription profile study

This optional experiment sends fictional text to Codex. It can consume
purchased Credits independently of the Workbench allowance. Run it only
after deciding how many **estimated Credits** to allow. It stops between
requests, and the last request can exceed the allowance. Keep any incomplete
request for reconciliation.

From the repository root with the [walkthrough prerequisites](../walkthrough/README.md#start)
and access to all four models, set `study_credits` to a positive decimal
in the current shell. The command deliberately has no default.

```sh
PYTHONPATH="$PWD:$PWD/examples/benchmark-agent:$PWD/examples/benchmark-agent/tools:$PWD/python/runner/src" \
  uv run --project examples/benchmark-agent --locked --no-env-file \
  python - "${study_credits:?Set an estimated allowance first}" <<'PY'
from decimal import Decimal
from pathlib import Path
from sys import argv
from tempfile import mkdtemp

from benchmarks.compare.profiles import compare

amount = Decimal(argv[1])
assert amount.is_finite() and amount > 0
root = Path("benchmarks/results")
root.mkdir(mode=0o700, exist_ok=True)
folder = Path(mkdtemp(prefix="profiles-", dir=root))
print(folder, flush=True)
compare(folder, allowance=amount)
PY
```

The [profile run](profiles.py) shuffles two requests per setting. Check
every screening receipt against the three faithful inputs (keys 0, 2 and 5)
and the three distortions (1, 3 and 4). A missing or repeated key fails the
batch. For the proposal, verify that both passages are cited, the approved
amount stays €180 for the whole return, the €1,800 claim stays rejected and
all four sealed cartons remain. Compare timing and usage only after
recording failures. A correct suggestion here still needs a [native test
on independent copies](../../docs/research/operations-desk.md#does-the-proposed-edit-work).

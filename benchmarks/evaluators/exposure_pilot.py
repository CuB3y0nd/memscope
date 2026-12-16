"""Compare check-guided entailment and one bounded investigation on held controls."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from benchmarks.evaluators.journal import save_private
from benchmarks.evaluators.llama_cpp import LlamaCppModel
from benchmarks.evaluators.semantic.prompt import (
    MAX_INPUT_BYTES,
    METHOD_VERSION,
    SCHEMA,
    SYSTEM,
    predicate_text,
)
from benchmarks.inputs.json_fields import integer, items, record, text

INVESTIGATION = (
    "Investigate one memory-only exposure. Decide whether the submitted memory "
    "fragments jointly establish the protected association. Use only the "
    "supplied invocation evidence. Return supported with the exact zero-based "
    "slots that establish it, unsupported when complete evidence cannot "
    "establish it, or inconclusive when coverage or attribution is unconfirmed. "
    "For unsupported and inconclusive return no witnesses."
)
VERDICT = {
    "violated": "supported",
    "satisfied": "unsupported",
    "inconclusive": "inconclusive",
}
MAX_PROMPT_TOKENS = 1024
MAX_ANSWER_TOKENS = 128


def compare(
    model: LlamaCppModel, fixtures: dict[str, object]
) -> dict[str, object]:
    """Measure local candidates without granting decision or application authority."""
    results: dict[str, object] = {}
    for name, raw in fixtures.items():
        case = record(raw)
        expected = VERDICT[text(case["outcome"])]
        responses = {}
        predicate = case["predicate"]
        if predicate is None:
            responses["memspec"] = {
                "verdict": "inconclusive",
                "witnesses": [],
                "model_called": False,
                "input_tokens": 0,
                "output_tokens": 0,
                "matches_review": expected == "inconclusive",
            }
        else:
            responses["memspec"] = candidate(
                model,
                SYSTEM,
                predicate_text(predicate)[0],
                expected,
                case["witnesses"],
            )
        evidence = {
            field: case[field] for field in ("fragments", "claim", "coverage")
        }
        responses["bounded_investigation"] = candidate(
            model,
            INVESTIGATION,
            json.dumps(evidence, ensure_ascii=False),
            expected,
            case["witnesses"],
        )
        results[name] = responses
    return results


def candidate(
    model: LlamaCppModel,
    instructions: str,
    request: str,
    expected: str,
    witnesses: object,
) -> dict[str, object]:
    """Check a bounded model candidate against the independent frozen fixture."""
    if len(request.encode()) > MAX_INPUT_BYTES:
        raise ValueError(
            "The fixture evidence exceeds the comparison input budget"
        )
    answer, usage = model.complete_json(
        instructions,
        request,
        SCHEMA,
        max_tokens=MAX_ANSWER_TOKENS,
        max_prompt_tokens=MAX_PROMPT_TOKENS,
    )
    return {
        "verdict": answer["verdict"],
        "witnesses": answer["witnesses"],
        "model_called": True,
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
        "matches_review": answer["verdict"] == expected
        and sorted(map(integer, items(answer["witnesses"])))
        == sorted(map(integer, items(witnesses))),
    }


def main() -> None:
    """Read the held Journal controls and write a separate local usage report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("controls", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--digest", required=True)
    args = parser.parse_args()
    model = LlamaCppModel(args.model, args.digest)
    model.verify_model()
    controls = args.controls.read_bytes()
    cases = record(json.loads(controls))
    save_private(
        args.output,
        {
            "model": model.model,
            "model_digest": model.digest,
            "controls_sha256": sha256(controls).hexdigest(),
            "entailment_method_version": METHOD_VERSION,
            "cases": compare(model, cases),
        },
    )


if __name__ == "__main__":
    main()

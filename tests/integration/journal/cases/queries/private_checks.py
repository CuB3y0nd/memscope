"""Verify approved semantic checks stay private and preserve exact evidence."""

import json
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from transport.http import READ_TOKEN, SOURCE_ID, request, submit

from cases.queries.checks import spec


def _private_check(directory: Path) -> None:
    """Approve a frozen input, verify a verdict, and read the stored result."""
    source = directory / "recall.mspec"
    source.write_text(
        """criterion supports = "Returned memory must support the independent fact.";

rule sufficient(required: Collection<String>) {
    on Retrieval as e;
    let recalled = map hit in e.payload.hits { content.text(hit.memory.content) };
    require semantic.satisfies(actual: recalled, evidence: required, criterion: supports);
}
""",
        encoding="utf-8",
    )
    rule = str(
        spec(
            "approve",
            str(source),
            "--rule",
            "sufficient",
            "--source",
            SOURCE_ID,
            "--basis",
            "Approved recall control.",
        )
    )
    data = directory / "input.json"
    data.write_text(
        json.dumps(
            {
                "parameter": "required",
                "texts": ["The west storage room has the archive."],
                "provenance": {
                    "source": "Independent archive inventory",
                    "location": "Current storage entry",
                    "sha256": "a" * 64,
                },
            }
        ),
        encoding="utf-8",
    )
    input_id = str(spec("approve-input", str(data), "--rule-id", rule))
    assert "already approved" in str(
        spec("approve-input", str(data), "--rule-id", rule, success=False)
    )
    event_id = str(uuid.uuid4())
    receipt = submit(
        [
            {
                "event_id": event_id,
                "operation_id": str(uuid.uuid4()),
                "payload": {
                    "kind": "retrieval",
                    "query": "Where is the archive?",
                    "hits": [
                        {
                            "native_id": "a",
                            "text": "The archive is in the western storage room.",
                            "mutation_event_id": None,
                        }
                    ],
                },
            }
        ]
    )[0]
    through = receipt["position"]
    assert _select(
        rule, input_id, event_id, str(int(through) - 1), success=False
    )
    prepared = _select(rule, input_id, event_id, through)
    assert isinstance(prepared, dict)
    check_id = str(prepared["check_id"])
    assert prepared["request"]["actual"] == [
        "The archive is in the western storage room."
    ]
    assert prepared["request"]["evidence"] == [
        "The west storage room has the archive."
    ]
    assert _select(rule, input_id, event_id, through) == prepared
    request(f"checks/{check_id}", 404, token=READ_TOKEN)
    assert spec("read-check", "--check-id", check_id, success=False)
    assert spec("prepare-check", "--check-id", check_id) == prepared

    judgment = directory / "judgment.json"
    decision = {
        "request_sha256": "0" * 64,
        "holds": True,
        "witnesses": [0],
        "basis": "The two phrasings identify the same room.",
    }
    judgment.write_text(json.dumps(decision), encoding="utf-8")
    finish = ["verify-check", str(judgment), "--check-id", check_id]
    assert spec(*finish, success=False)
    decision["request_sha256"] = prepared["request_sha256"]
    decision["witnesses"] = [1]
    judgment.write_text(json.dumps(decision), encoding="utf-8")
    assert spec(*finish, success=False)
    decision["witnesses"] = [0]
    judgment.write_text(json.dumps(decision), encoding="utf-8")
    result = spec(*finish)
    assert isinstance(result, dict)
    assert result["outcome"] == "satisfied"
    assert result["requirements"] == [True]
    assert result["input_id"] == input_id
    assert result["through"] == through
    assert spec("read-check", "--check-id", check_id) == result
    assert spec(*finish) == result
    decision["holds"] = False
    decision["witnesses"] = []
    judgment.write_text(json.dumps(decision), encoding="utf-8")
    assert spec(*finish, success=False)
    finalized = _select(rule, input_id, event_id, through)
    assert isinstance(finalized, dict) and finalized["request"] is None
    request(f"checks/{check_id}", 404, token=READ_TOKEN)

    # Without a reviewed completeness basis, Core records Unknown directly.
    event_id, through = _empty_retrieval()
    unknown = _select(rule, input_id, event_id, through, complete=False)
    assert isinstance(unknown, dict) and unknown["request"] is None
    unknown_result = spec("read-check", "--check-id", unknown["check_id"])
    assert isinstance(unknown_result, dict)
    assert unknown_result["outcome"] == "inconclusive"
    assert unknown_result["judgment"] is None
    assert unknown_result["coverage_basis"] is None

    event_id, through = _empty_retrieval()
    no_input = _select(rule, None, event_id, through)
    assert isinstance(no_input, dict) and no_input["request"] is None
    no_input_result = spec("read-check", "--check-id", no_input["check_id"])
    assert isinstance(no_input_result, dict)
    assert no_input_result["outcome"] == "inconclusive"
    assert (
        no_input_result["input_id"] is None
        and no_input_result["coverage_basis"]
    )

    empty_collection = json.loads(data.read_text(encoding="utf-8"))
    empty_collection["texts"] = []
    data.write_text(json.dumps(empty_collection), encoding="utf-8")
    empty_input = str(spec("approve-input", str(data), "--rule-id", rule))
    event_id, through = _empty_retrieval()
    empty_request = _select(rule, empty_input, event_id, through)
    assert isinstance(empty_request, dict)
    assert empty_request["request"]["evidence"] == []

    # A verified complete empty native response can supply negative evidence.
    event_id, through = _empty_retrieval()
    absent = _select(rule, input_id, event_id, through)
    assert isinstance(absent, dict) and absent["request"]["actual"] == []
    decision["request_sha256"] = absent["request_sha256"]
    decision["basis"] = (
        "No possible witness is present in this complete response."
    )
    judgment.write_text(json.dumps(decision), encoding="utf-8")
    violated = spec(
        "verify-check", str(judgment), "--check-id", absent["check_id"]
    )
    assert isinstance(violated, dict) and violated["outcome"] == "violated"

    event_id, through = _empty_retrieval()
    waiting = _select(rule, input_id, event_id, through)
    assert isinstance(waiting, dict) and waiting["request"] is not None
    assert spec("revoke", "--rule-id", rule) is None
    assert spec(
        "prepare-check", "--check-id", waiting["check_id"], success=False
    )
    decision["request_sha256"] = waiting["request_sha256"]
    judgment.write_text(json.dumps(decision), encoding="utf-8")
    assert spec(
        "verify-check",
        str(judgment),
        "--check-id",
        waiting["check_id"],
        success=False,
    )
    assert spec("read-check", "--check-id", check_id) == result
    print(
        "Private semantic checks passed: satisfied, violated, inconclusive, "
        "duplicate input, early cutoff, revocation, and read isolation."
    )


def _select(
    rule: str,
    input_id: str | None,
    event_id: str,
    through: str,
    *,
    complete: bool = True,
    success: bool = True,
) -> object:
    """Bind an independent inventory to a selected response at the supplied cut."""
    coverage = (
        ("--coverage-basis", "The fixture captures every native hit.")
        if complete
        else ()
    )
    binding = (
        (
            "--input-id",
            input_id,
            "--basis",
            "The inventory applies to this search.",
        )
        if input_id is not None
        else ()
    )
    return spec(
        "select-recall",
        "--rule-id",
        rule,
        "--source",
        SOURCE_ID,
        "--event",
        event_id,
        "--through",
        through,
        *binding,
        *coverage,
        success=success,
    )


def _empty_retrieval() -> tuple[str, str]:
    """Record a distinct actual-shaped empty response and get its committed position."""
    event_id = str(uuid.uuid4())
    receipt = submit(
        [
            {
                "event_id": event_id,
                "operation_id": str(uuid.uuid4()),
                "payload": {
                    "kind": "retrieval",
                    "query": "Control",
                    "hits": [],
                },
            }
        ]
    )[0]
    return event_id, str(receipt["position"])


def main() -> None:
    """Run the selected check against a disposable Journal."""
    with TemporaryDirectory() as directory:
        _private_check(Path(directory))


if __name__ == "__main__":
    main()

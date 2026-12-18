"""Check what can leave a prepared investigation during a manual trial."""

import json

import pytest

from benchmarks.walkthrough.analyst import _outbound


def test_manual_trial_only_shares_the_two_verified_passages() -> None:
    """Never complete partial evidence from the answer key or include a third field."""
    case = {
        "source": "Original",
        "seeded_memory": "Stored",
        "expectation": "private",
    }
    passage = {
        "status": "read",
        "earlier": False,
        "later": False,
        "address": "private",
    }
    source = {**passage, "text": "Original", "citation": 2}
    fields = [
        {
            "kind": "stored_memory",
            "passage": {**passage, "text": "Stored", "citation": 1},
        },
        {"kind": "source_message", "passage": source},
    ]
    context: dict[str, object] = {
        "question": "What changed?",
        "requirement": "Preserve meaning",
        "finding": "private",
        "initial_evidence": fields,
    }
    result = _outbound(context, case)
    assert result["source_message"] == {"text": "Original", "citation": 2}
    assert "private" not in json.dumps(result)
    for invalid in (
        fields[:1],
        fields * 2,
        fields + [{"kind": "model_use", "passage": passage}],
    ):
        with pytest.raises(ValueError):
            _outbound({**context, "initial_evidence": invalid}, case)
    with pytest.raises(ValueError):
        _outbound(
            {
                **context,
                "initial_evidence": [
                    {
                        "kind": "stored_memory",
                        "passage": {"status": "unavailable"},
                    }
                ],
            },
            case,
        )
    source["later"] = True
    with pytest.raises(ValueError):
        _outbound(context, case)
    source.update(later=False, text="Different")
    with pytest.raises(ValueError):
        _outbound(context, case)

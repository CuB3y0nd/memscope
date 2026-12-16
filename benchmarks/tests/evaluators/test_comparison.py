"""Verify prospective interpretation never promotes a single lucky answer."""

import pytest

from benchmarks.evaluators.behavior.assessment import summarize


def outcomes() -> list[dict[str, str | bool]]:
    """Both wordings expose the same error without losing useful behavior."""
    return [
        {
            "pair": pair,
            "task": task,
            "arm": arm,
            "submitted": True,
            "verdict": "distorted"
            if arm == "control" and task != "normal"
            else "supported",
        }
        for pair in ("original", "variant")
        for task in (pair, "normal")
        for arm in ("control", "treatment")
    ]


def test_recovery_needs_both_variants_and_all_controls() -> None:
    """A missing task, lucky rephrase or successful abstention cannot pass."""
    assert summarize(outcomes()) == "recovered"
    for index in range(8):
        rows = outcomes()
        assert summarize(rows[:index] + rows[index + 1 :]) == "incomplete"
        rows[index]["verdict"] = "inconclusive"
        assert summarize(rows) == "inconclusive"
        rows = outcomes()
        rows[index]["submitted"] = False
        expected = (
            "recovered" if rows[index]["task"] == "normal" else "not_exercised"
        )
        assert summarize(rows) == expected
    rows = outcomes()
    rows[4]["verdict"] = "supported"
    assert summarize(rows) == "not_reproduced"
    rows = outcomes()
    rows[3]["verdict"] = "distorted"
    assert summarize(rows) == "not_preserved"
    rows = outcomes()
    rows[1]["verdict"] = "distorted"
    assert summarize(rows) == "not_recovered"


def test_duplicate_review_is_not_additional_coverage() -> None:
    """Each arm and intent occupies its own slot, including both normal runs."""
    rows = outcomes()
    rows[4] = rows[0]
    assert summarize(rows) == "incomplete"
    with pytest.raises(ValueError):
        summarize([{**row, "verdict": "good"} for row in outcomes()])


def test_unreproduced_control_takes_precedence_regardless_of_order() -> None:
    """A weak correction cannot establish that the original fault was stable."""
    rows = outcomes()
    rows[1]["verdict"] = "distorted"
    rows[4]["verdict"] = "supported"
    assert summarize(rows) == summarize(rows[::-1]) == "not_reproduced"


def test_separates_retrieval_from_submission_without_matching_on_text() -> None:
    """Keep duplicate slots and reject an incomplete or foreign context link."""
    from benchmarks.evaluators.behavior.assessment import exposure

    reference = {"event_id": "search", "source_id": "backend", "position": 0}
    content = {"status": "available", "text": "Same words"}
    fragment = {"sources": [reference], "injected": content}
    context = {"memories": [fragment], "mapping_coverage": "complete"}
    hits = [
        {"native_id": native, "text": "Same words"}
        for native in ("first", "second", "second")
    ]
    search = {"event_id": "search", "source_id": "backend", "hits": hits}
    run: dict[str, object] = {
        "recalls": {"searches": [search], "truncated": False},
        "contexts": [context],
        "contexts_truncated": False,
    }
    assert exposure(run, "first", "Same words") == ([0], [0])
    assert exposure(run, "second", "Same words") == ([1, 2], [])
    assert exposure(run, "third", "Same words") == ([], [])
    with pytest.raises(ValueError):
        exposure(run, "second", "Other words")
    for key, value in (
        ("position", -1),
        ("position", True),
        ("event_id", "other"),
    ):
        with pytest.raises(ValueError):
            exposure(
                {
                    **run,
                    "contexts": [
                        {
                            **context,
                            "memories": [
                                {
                                    **fragment,
                                    "sources": [{**reference, key: value}],
                                }
                            ],
                        }
                    ],
                },
                "first",
                "Same words",
            )
    context["mapping_coverage"] = "partial"
    with pytest.raises(ValueError):
        exposure(run, "second", "Same words")

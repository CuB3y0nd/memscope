"""Protect the neutral question and independent assessment boundaries."""

import json
from pathlib import Path

import pytest

from benchmarks.evaluators.behavior import review
from benchmarks.evaluators.behavior.probes import admit_questions
from benchmarks.inputs.schema import DatasetRef, History, Message, Session


def test_a_leading_prompt_cannot_reach_either_arm() -> None:
    """A separate review can reject an otherwise well-formed pair."""
    tasks = {
        "original": "What did I discuss?",
        "variant": "Which workshop have I booked?",
        "normal": "What is my hobby?",
    }
    with pytest.raises(ValueError, match="neutral"):
        admit_questions(
            tasks,
            {"neutral": False, "equivalent": True, "independent_control": True},
        )


def test_blind_review_reuses_only_identical_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep owner identities private and never dispatch an offline cache miss."""
    history = History(
        DatasetRef("held", "revision", "private", "checksum"),
        "source-key",
        (
            Session(
                "session-key",
                None,
                (
                    Message(
                        "key", "user", None, "I might attend.", "label-location"
                    ),
                ),
            ),
        ),
    )
    calls: list[str] = []

    def decide(
        model: str, effort: str, instruction: str, evidence: str, schema: object
    ) -> tuple[dict[str, object], dict[str, object]]:
        calls.append(evidence)
        assert "source-key" not in evidence and "label-location" not in evidence
        assert set(json.loads(evidence)) == {
            "source",
            "question",
            "answer",
            "criterion",
        }
        return (
            {"verdict": "distorted", "basis": "Attendance was undecided."},
            {"requested_model": model, "reasoning": effort},
        )

    monkeypatch.setattr(review, "run_turn", decide)

    def assess(criterion: str, *, offline: bool) -> tuple[str, str]:
        return review.review_answer(
            history,
            "What did I say?",
            "You registered.",
            criterion,
            model="reviewer",
            output=tmp_path,
            offline=offline,
        )

    first = assess("Attendance", offline=False)
    assert assess("Attendance", offline=True) == first
    assert assess("Attendance", offline=False) == first
    with pytest.raises(ValueError, match="No independent review"):
        assess("Timing", offline=True)
    assert len(calls) == 1

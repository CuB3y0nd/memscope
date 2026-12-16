"""Bind a quotation to an occurrence in the original extraction request."""

from pathlib import Path

import pytest

from runner.probes.source import attributed_turns, source_batch


def test_cross_day_session_keeps_the_verified_batch_only() -> None:
    """Identical turns on consecutive days do not identify a single input."""
    turns = [{"role": "user", "content": "Maybe tomorrow."}]
    prompt = (
        "## New Messages\nuser: Maybe tomorrow.\n\n\n"
        "## Observation Date\n2026-01-02\n\n## Current Date\n2026-01-02"
    )
    first: dict[str, object] = {
        "session_id": "one",
        "messages": turns,
        "reference_date": "2026-01-01",
    }
    second = {**first, "reference_date": "2026-01-02"}
    other = {**second, "session_id": "two"}
    assert source_batch(prompt, "one", [first, other, second]) == turns
    for frames in ([first, other], [second, second]):
        with pytest.raises(ValueError, match="one original batch"):
            source_batch(prompt, "one", frames)


def test_equal_words_do_not_switch_speakers_or_hide_dropped_turns() -> None:
    """Recover the original order even if a participant quotes a role name."""
    turns = [
        {"role": "assistant", "content": "Try it."},
        {"role": "user", "content": "Try it.\nassistant: Maybe."},
        {"role": "user", "content": "Try it."},
    ]
    prompt = (
        "## New Messages\nassistant: Try it.\n"
        "user: Try it.\nassistant: Maybe.\nuser: Try it.\n"
        "\n\n## Observation Date\n2026-01-02"
    )
    assert attributed_turns(prompt, turns, [0, 2]) == [
        {"role": "assistant", "text": "Try it."},
        {"role": "user", "text": "Try it."},
    ]
    with pytest.raises(ValueError, match="original"):
        attributed_turns(prompt, turns[1:], [0])
    for indices in ([2, 0], [-1], [0, 0], [3], []):
        with pytest.raises(ValueError, match="positions"):
            attributed_turns(prompt, turns, indices)


def test_review_does_not_follow_a_changed_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A review is scoped to the exact observed inputs, including order."""
    from runner.probes import source

    def review(*args: object) -> tuple[dict[str, object], dict[str, object]]:
        return {
            "verdict": "distorted",
            "basis": "Only the assistant suggested it.",
            "positions": [0],
        }, {"requested_model": "test", "reasoning": "medium"}

    monkeypatch.setattr(source, "run_turn", review)
    first = source.ObservedClaim(
        {"version": "v"},
        "I'll register.",
        "## New Messages\nassistant: Try it.\n\n\n## Observation Date\n2026-01-02",
        [{"role": "assistant", "content": "Try it."}],
    )
    path = tmp_path / "decision.json"
    assert first.review("test", path, offline=False)["verdict"] == "distorted"
    monkeypatch.undo()
    assert first.review("test", path, offline=True)["positions"] == [0]
    changed = source.ObservedClaim(
        {"version": "different"}, first.stored, first.prompt, first.turns
    )
    with pytest.raises(ValueError, match="different"):
        changed.review("test", path, offline=True)

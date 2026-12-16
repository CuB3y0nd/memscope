"""Recheck decisions against the exact operation without an online retry."""

from pathlib import Path

import pytest

from benchmarks.evaluators.journal import save_private
from runner.discovery.audit import _screen
from runner.discovery.evidence import Batch
from runner.discovery.monitor import check_screen
from runner.probes.plan import digest
from runner.probes.source import ObservedClaim


def test_an_offline_decision_cannot_follow_a_substituted_write(
    tmp_path: Path,
) -> None:
    """The same positions are meaningless outside their original batch."""
    from runner.discovery.monitor import screen_key

    prompt = (
        "## New Messages\nuser: Maybe.\n\n\n## Observation Date\n2026-08-09"
    )
    statement = ObservedClaim(
        {"version": "one"},
        "Yes.",
        prompt,
        [{"role": "user", "content": "Maybe."}],
    )
    path = tmp_path / "screen.json"
    data: dict[str, object] = {
        "model": "example",
        "request": screen_key([statement], "example"),
        "decision": {
            "unflagged": [],
            "suspects": [{"write": 0, "turns": [0]}],
            "uncertain": [],
        },
        "usage": {
            "requested_model": "example",
            "reasoning": "medium",
            "elapsed_seconds": 2.0,
        },
    }
    save_private(path, data)
    assert check_screen(path, [statement], "example") == {0: (0,)}
    for other in (
        ObservedClaim(
            {"version": "two"}, statement.stored, prompt, statement.turns
        ),
        ObservedClaim(statement.references, "Maybe.", prompt, statement.turns),
    ):
        with pytest.raises(ValueError):
            check_screen(path, [other], "example")
    with pytest.raises(ValueError):
        check_screen(path, [statement], "different")

    # An apparent early warning is invalid if the interval cannot fit even
    # the measured model call, regardless of the stored decision's validity.
    batch = tmp_path / "batch.json"
    save_private(batch, {"source": "one"})
    save_private(
        tmp_path / "status.json",
        {
            "batch": digest(batch),
            "writes": 1,
            "receipt": digest(path),
            "started_ns": 100,
            "finished_ns": 1_000_000_100,
        },
    )
    with pytest.raises(ValueError, match="elapsed"):
        _screen(tmp_path, Batch(batch, 1, 10, [statement]), "example")

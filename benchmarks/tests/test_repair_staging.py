"""Check the stopped target's complete native generation promotion."""

from hashlib import sha256
from pathlib import Path

import pytest
from memscope_runner.repair import stopped_target
from memscope_runner.storage import cold_manifest

from benchmarks.repair import staging


def _generation(path: Path, value: str) -> None:
    """Represent the two native stores with observable generation markers."""
    native = path / "native"
    native.mkdir(parents=True, exist_ok=True)
    (native / "history.sqlite").write_text(value)
    vectors = path / "qdrant"
    vectors.mkdir(exist_ok=True)
    (vectors / "collection").write_text(value)


def _contents(path: Path) -> tuple[str, str]:
    return (
        (path / "native/history.sqlite").read_text(),
        (path / "qdrant/collection").read_text(),
    )


@pytest.mark.parametrize("failure", [None, "expired", "uncertain"])
def test_promotion_exchanges_complete_generations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None
) -> None:
    """An expired approval or uncertain response never exposes mixed state."""
    target = tmp_path / "target"
    target.mkdir(mode=0o700)
    current = target / "state"
    _generation(current, "original")
    digest = sha256(cold_manifest(current, byte_limit=1024)).hexdigest()
    stages = []

    def authorize() -> None:
        stages.append(_contents(current))
        if failure == "expired":
            raise ValueError("expired")

    exchange = staging._exchange

    def after_exchange(left: Path, right: Path) -> None:
        exchange(left, right)
        raise OSError("lost acknowledgement")

    with stopped_target(target):
        staging.qualify_target_promotion(target)
        if failure == "uncertain":
            monkeypatch.setattr(staging, "_exchange", after_exchange)
        with staging.staged_target_state(
            target, expected_manifest_sha256=digest
        ) as stage:
            assert _contents(stage.path) == ("original", "original")
            _generation(stage.path, "changed")
            assert _contents(current) == ("original", "original")
            if failure == "expired":
                with pytest.raises(ValueError, match="expired"):
                    stage.promote(before_promote=authorize)
            elif failure == "uncertain":
                with pytest.raises(OSError, match="lost acknowledgement"):
                    stage.promote(before_promote=authorize)
            else:
                manifest = stage.promote(before_promote=authorize)
                assert cold_manifest(current, byte_limit=1024) == manifest
        assert stages == [("original", "original")]
        with (
            pytest.raises(ValueError, match="reconciliation"),
            staging.staged_target_state(
                target, expected_manifest_sha256=digest
            ),
        ):
            pytest.fail("A retained intent must prevent automatic replay")
        if failure == "expired":
            assert staging.promotion_state(target) == "pending"
            assert _contents(current) == ("original", "original")
        else:
            assert staging.promotion_state(target) == "promoted"
            assert _contents(current) == ("changed", "changed")
            assert _contents(target / "promotion/state") == (
                "original",
                "original",
            )

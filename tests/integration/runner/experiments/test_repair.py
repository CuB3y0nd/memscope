"""Exercise the exact dispatch and independent review boundaries."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from memscope_runner.fields import record
from qdrant_client.models import Record

from benchmarks.repair.comparison.evidence import register_original
from benchmarks.repair.workload import VerificationSlot
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.paired import PairedSnapshot
from benchmarks.runner.mem0.replacement import (
    PartialReplacement,
    Replacement,
    points_digest,
    replace_content,
)


def test_authorization_expires_after_final_readback() -> None:
    """Reject a late expiry immediately before the one allowed write."""
    before = Record(
        id=1,
        vector=[0.3],
        payload={"user_id": "one", "history_id": "one", "data": "old"},
    )
    store = Mock()
    store.history.return_value = []
    vectors = store.vector_store
    vectors.collection_name = "exclusive"
    vectors.client.collection_exists.return_value = False
    vectors.client.scroll.return_value = ([before], None)
    vectors.client.count.return_value.count = 1

    def reject() -> None:
        vectors.client.count.assert_called_once()
        raise ValueError("expired")

    change = Replacement("1", "old", "new")
    with pytest.raises(ValueError, match="expired"):
        replace_content(
            store, "one", {"1": before}, change, before_update=reject
        )
    store.update.assert_not_called()

    vectors.client.scroll.side_effect = [
        ([before], None),
        (
            [
                before.model_copy(
                    update={
                        "payload": {**record(before.payload), "data": "new"}
                    }
                )
            ],
            None,
        ),
    ]
    with pytest.raises(PartialReplacement, match="index") as error:
        replace_content(store, "one", {"1": before}, change)
    store.update.assert_called_once_with("1", text="new")
    assert error.value.points_sha256 != points_digest({"1": before})


@pytest.mark.parametrize(
    "field", ["check", "subject", "data", "actual", "evidence"]
)
def test_pending_review_rejects_substitution(
    field: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject changed approval, subject, reference or actual application data."""
    approval: dict[str, object] = {"id": "approved", "revision": "1"}
    subject: dict[str, object] = {"source_id": "run", "event_id": "result"}
    reference: dict[str, object] = {"id": "reference", "revision": "1"}
    slot = VerificationSlot(approval, reference, ("condition",))
    predicate: dict[str, object] = {
        "actual": "response",
        "evidence": ["condition"],
    }
    pending: dict[str, object] = {
        "check": approval,
        "subject": subject,
        "data": reference,
        "requests": [predicate],
    }
    command = Mock(side_effect=[{"status": "pending", "job_id": "id"}, pending])
    monkeypatch.setattr("benchmarks.repair.workload.check", command)
    if field in predicate:
        predicate[field] = "different"
    else:
        pending[field] = {"id": "different"}
    with pytest.raises(ValueError, match="operands"):
        slot.pending(Path("memscope"), subject, "response")
    assert command.call_count == 2


def test_ingestion_readback_never_claims_a_task_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-task baseline can only import record readbacks after the write."""
    native = tmp_path / "native"
    native.mkdir()
    (native / "manifest.json").write_bytes(b"sealed")
    artifact = PairedSnapshot(native, "a" * 64)
    journal = AttemptJournal(
        "http://127.0.0.1:1", "private", {"backend": {"id": "source"}}
    )

    def observe(directory: Path, manifest: dict[str, object]) -> None:
        (directory / "journal-import.json").write_text(json.dumps(manifest))

    monkeypatch.setattr(
        "benchmarks.repair.comparison.evidence.import_snapshot", observe
    )
    rows: list[dict[str, object]] = [
        {
            "source_id": "source",
            "position": "10",
            "observation": {"event_id": "write"},
        },
        {
            "source_id": "source",
            "position": "9",
            "observation": {"event_id": "operation"},
        },
    ]
    values = {"original": "First", "other": "Second"}
    register_original(
        journal, artifact, "approved", values, "2026-12-18T00:00:00Z", rows
    )
    for index, (identity, actual) in enumerate(values.items()):
        manifest = json.loads(
            (tmp_path / f"readback-{index}.json").read_bytes()
        )
        assert manifest["readback"] == {
            "kind": "record",
            "native_id": identity,
            "text": actual,
        }
        assert manifest["snapshot"]["through"] == "10"
        assert manifest["snapshot"]["through_event"] == {
            "source_id": "source",
            "event_id": "write",
        }
        assert manifest["snapshot"]["artifacts"][0]["sha256"] == artifact.sha256

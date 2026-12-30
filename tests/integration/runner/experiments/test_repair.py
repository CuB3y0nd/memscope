"""Exercise the exact dispatch and independent review boundaries."""

import json
from hashlib import md5
from pathlib import Path
from unittest.mock import Mock, call

import pytest
from memscope_runner.fields import record
from memscope_runner.workflow.concerns import ANSWER_PREFIX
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
    replace_on_copy,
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


def _point(identity: int, body: str, vector: float) -> Record:
    return Record(
        id=identity,
        vector=[vector],
        payload={
            "data": body,
            "user_id": "one",
            "history_id": "one",
            "hash": md5(body.encode(), usedforsecurity=False).hexdigest(),
            "text_lemmatized": body,
        },
    )


@pytest.mark.parametrize(
    ("second", "reason"),
    [
        (Replacement("1", "old", "another"), "distinct"),
        (Replacement("2", "stale", "another"), "previous content"),
        (Replacement("3", "old", "another"), "previous content"),
    ],
)
def test_copy_preflights_every_target(second: Replacement, reason: str) -> None:
    """A bad later operation cannot leave an earlier change in the copy."""
    before = {"1": _point(1, "old", 0.3), "2": _point(2, "old", 0.4)}
    store = Mock()
    with pytest.raises(ValueError, match=reason):
        replace_on_copy(
            store, "one", before, (Replacement("1", "old", "new"), second)
        )
    store.update.assert_not_called()


@pytest.mark.parametrize("second_index_valid", [False, True])
def test_copy_accepts_only_the_complete_native_edit_set(
    second_index_valid: bool,
) -> None:
    """Verify native index and history for each changed record."""
    first = _point(1, "shared prior body", 0.3)
    second = _point(2, "shared prior body", 0.4)
    untouched = _point(3, "shared prior body", 0.5)
    new_first = _point(1, "first correction", 0.6)
    new_second = _point(
        2, "second correction", 0.7 if second_index_valid else 0.4
    )
    before = {"1": first, "2": second, "3": untouched}
    expected = {"1": new_first, "2": new_second, "3": untouched}
    store = Mock()
    vectors = store.vector_store
    vectors.collection_name = "exclusive"
    vectors.client.collection_exists.return_value = False
    vectors.client.count.return_value.count = len(before)
    vectors.client.scroll.side_effect = [
        ([first, second, untouched], None),
        ([new_first, second, untouched], None),
        ([new_first, second, untouched], None),
        ([new_first, new_second, untouched], None),
    ]
    store.history.side_effect = [
        [],
        [
            {
                "id": "history-1",
                "event": "UPDATE",
                "old_memory": "shared prior body",
                "new_memory": "first correction",
            }
        ],
        [],
        [
            {
                "id": "history-2",
                "event": "UPDATE",
                "old_memory": "shared prior body",
                "new_memory": "second correction",
            }
        ],
    ]
    changes = tuple(
        Replacement(native_id, "shared prior body", body)
        for native_id, body in (
            ("1", "first correction"),
            ("2", "second correction"),
        )
    )

    if second_index_valid:
        assert replace_on_copy(store, "one", before, changes) == expected
    else:
        with pytest.raises(PartialReplacement, match="index") as error:
            replace_on_copy(store, "one", before, changes)
        assert error.value.points_sha256 == points_digest(expected)
    assert store.update.call_args_list == [
        call("1", text="first correction"),
        call("2", text="second correction"),
    ]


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


def test_all_repair_predicates_bind_to_the_same_observed_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A paired run accepts Core's expanded review without allowing substitutions."""
    approval: dict[str, object] = {"id": "approved", "revision": "1"}
    subject: dict[str, object] = {"source_id": "run", "event_id": "result"}
    reference: dict[str, object] = {"id": "reference", "revision": "1"}
    question = "Who may read the records?"
    slot = VerificationSlot(
        approval, reference, (question, ANSWER_PREFIX + "{}")
    )
    correct: dict[str, object] = {
        "actual": "The auditor.",
        "evidence": [question, "Authorized auditor only."],
    }
    fault = correct | {"evidence": [question, "Claims unrestricted access."]}
    pending: dict[str, object] = {
        "check": approval,
        "subject": subject,
        "data": reference,
        "requests": [correct, fault],
    }
    command = Mock()
    monkeypatch.setattr("benchmarks.repair.workload.check", command)
    registration = {"status": "pending", "job_id": "id"}
    command.side_effect = [registration, pending]
    assert slot.pending(Path("memscope"), subject, "The auditor.") == (
        registration,
        pending,
    )
    for substitution in (
        {"actual": "Everyone."},
        {"evidence": ["Who already read the records?", "Claims access."]},
    ):
        command.side_effect = [
            registration,
            pending | {"requests": [correct, fault | substitution]},
        ]
        with pytest.raises(ValueError, match="operands"):
            slot.pending(Path("memscope"), subject, "The auditor.")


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

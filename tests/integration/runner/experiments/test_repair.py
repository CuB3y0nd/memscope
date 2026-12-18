"""Exercise the exact dispatch and independent review boundaries."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from backends.mem0.suite.snapshots.paired import PairedSnapshot
from backends.mem0.suite.snapshots.replacement import (
    PartialReplacement,
    Replacement,
    points_digest,
    replace_content,
)
from benchmark_agent.profile import PROFILE
from httpx import Client
from qdrant_client.models import Record

from benchmarks.inputs.json_fields import record
from benchmarks.repair.workload import VerificationSlot
from runner.experiments.checkpoint_evidence import register_original
from runner.fixture.extraction import seeded_extraction
from runner.fixture.provider import provider
from runner.restored.acceptance import AttemptJournal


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


def test_seed_is_one_extraction_and_cannot_answer_tasks() -> None:
    """Forward only embeddings for the note and seed, then close the fixture."""
    model = PROFILE["embedding"]["name"]
    note = "Requires confirmation."
    memory = "Confirmed."
    usage: list[dict[str, object]] = []
    with (
        provider("unused", embedding_model=model) as (port, posted),
        seeded_extraction(
            f"http://127.0.0.1:{port}/v1", note, memory, usage
        ) as base,
        Client(base_url=base, trust_env=False) as client,
    ):
        body = {"model": model, "input": [f"user: {note} "]}
        client.post("embeddings", json=body).raise_for_status()
        response = client.post(
            "chat/completions",
            json={
                "model": PROFILE["extraction"]["name"],
                "messages": [{"role": "user", "content": note}],
            },
        ).raise_for_status()
        raw = response.json()["choices"][0]["message"]["content"]
        assert json.loads(raw) == {"memory": [{"text": memory}]}
        client.post(
            "embeddings", json={"model": model, "input": [memory]}
        ).raise_for_status()
        assert (
            client.post(
                "chat/completions", json={"model": PROFILE["answer"]["name"]}
            ).status_code
            == 400
        )
    assert [json.loads(raw)["input"] for raw in posted] == [
        [f"user: {note} "],
        [memory],
    ]
    assert len(usage) == 3 and usage[1]["provider"] == "seeded"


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
        "runner.experiments.checkpoint_evidence.import_snapshot", observe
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

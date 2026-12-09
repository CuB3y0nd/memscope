"""Verify terminal evidence at the reference Target's task boundary."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Never

import pytest
from memscope import (
    CaptureConfig,
    CaptureSource,
    Collector,
    TaskCapture,
    TaskOutcome,
)
from run import run

from benchmarks.inputs.schema import DatasetRef, History, TaskInput

CAPTURE_CONFIG = CaptureConfig(
    "http://127.0.0.1:5700",
    CaptureSource("backend", "A" * 32),
    CaptureSource("execution", "B" * 32),
)


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (RuntimeError("provider failed"), "failed"),
        (KeyboardInterrupt(), "cancelled"),
    ],
)
def test_retains_context_and_original_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    error: BaseException,
    outcome: TaskOutcome,
) -> None:
    """Keep entry, context, and outcome while letting the original error escape."""

    @contextmanager
    def store(*_: object) -> Iterator[tuple[object, str]]:
        yield object(), "test"

    def answer(
        *_: object, on_context: Callable[[str | None], None], **kwargs: object
    ) -> Never:
        on_context("the recorded recall")
        raise error

    monkeypatch.setattr("run.open_store", store)
    monkeypatch.setattr("run.ingest", lambda *_: ({}, 0))
    monkeypatch.setattr(
        "run.recall",
        lambda *_: [
            {
                "native_id": "note",
                "text": "the recorded recall",
                "mutation_event_id": None,
            }
        ],
    )
    monkeypatch.setattr("run.answer_question", answer)
    batches: list[bytes] = []

    def capture(content: bytes) -> bool:
        batches.append(content)
        return True

    backend, execution = Collector(lambda _: True), Collector(capture)
    try:
        with pytest.raises(type(error)) as raised:
            run(
                backend,
                execution,
                tmp_path / "history.sqlite",
                TaskInput("question", "history", "Which note?", None, 0),
                History(
                    DatasetRef("fixture", "revision", "variant", "digest"),
                    "history",
                    (),
                ),
                capture_config=CAPTURE_CONFIG,
            )
        assert raised.value is error
    finally:
        assert backend.close()
        assert execution.close()
    started, context, terminal = [
        json.loads(batch)["events"][0] for batch in batches
    ]
    assert (
        started["session_id"] == context["session_id"] == terminal["session_id"]
    )
    assert started["payload"] == {
        "kind": "task_started",
        "run_id": context["payload"]["run_id"],
        "input": {"status": "available", "text": "Which note?"},
    }
    assert terminal["payload"] == {
        "kind": "task_result",
        "run_id": context["payload"]["run_id"],
        "outcome": outcome,
        "model": None,
        "output": None,
    }


def test_recorder_failure_preserves_original_native_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keep the original exception even if capture fails at both boundaries."""
    failure = OSError("native backend disconnected")
    boundaries: list[str] = []

    def record_start(*_: object, **_fields: object) -> Never:
        boundaries.append("start")
        raise RuntimeError("capture unavailable")

    def open_store(*_: object) -> Never:
        boundaries.append("native")
        raise failure

    def record_result(*_: object, **kwargs: object) -> Never:
        boundaries.append("result")
        raise RuntimeError("capture unavailable")

    monkeypatch.setattr("run.open_store", open_store)
    monkeypatch.setattr(TaskCapture, "record_start", record_start)
    monkeypatch.setattr(TaskCapture, "record_result", record_result)
    collector = Collector(lambda _: True)
    try:
        with pytest.raises(OSError) as caught:
            run(
                collector,
                collector,
                tmp_path / "history.sqlite",
                TaskInput("question", "history", "Which note?", None, 0),
                History(
                    DatasetRef("fixture", "revision", "variant", "digest"),
                    "history",
                    (),
                ),
                capture_config=CAPTURE_CONFIG,
            )
        assert caught.value is failure
        assert boundaries == ["start", "native", "result"]
    finally:
        assert collector.close()


def test_collections_cleanup_keeps_an_observed_interrupt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Leave the task interruption visible when disposable storage teardown fails."""
    from unittest.mock import Mock

    from replay.memory.store import open_store

    interrupted = KeyboardInterrupt()
    client = Mock()
    client.collection_exists.side_effect = lambda name: (
        not name.endswith("_entities")
    )
    client.delete_collection.side_effect = OSError("cleanup failed")
    store = Mock()
    store.vector_store.client = client
    monkeypatch.setattr("replay.memory.store.connect_store", lambda *_: store)

    with pytest.raises(KeyboardInterrupt) as caught:
        with open_store(
            tmp_path / "history.sqlite", "http://127.0.0.1:11434", 6333
        ):
            raise interrupted
    assert caught.value is interrupted
    client.delete_collection.assert_called_once()

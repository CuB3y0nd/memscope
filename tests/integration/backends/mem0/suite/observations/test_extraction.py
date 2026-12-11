"""Verify the probe's report when native effects and evidence diverge."""

import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import Client, MockTransport, Response
from memscope import Collector
from replay.memory.store import Memory

from benchmarks.inputs.schema import DatasetRef, History, Session, TaskInput
from suite.observations import extraction


def _workload() -> tuple[History, TaskInput]:
    history = History(
        DatasetRef("fixture", "", "", ""),
        "history",
        (Session("first", None, ()), Session("second", None, ())),
    )
    return history, TaskInput("task", history.history_id, "Question?", None, 2)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"prompt_eval_count": 11503, "eval_count": 1024}, (11503, 1024)),
        ({}, (None, None)),
        ({"prompt_eval_count": True, "eval_count": 1024}, (None, 1024)),
    ],
)
def test_preserves_completion_evidence_when_content_is_missing(
    counts: dict[str, object], expected: tuple[int | None, int | None]
) -> None:
    """Keep completion evidence even when the model returns no text."""
    body = {"done_reason": "length", "message": {"content": None}, **counts}
    with Client(
        transport=MockTransport(lambda _: Response(200, json=body))
    ) as client:
        store = SimpleNamespace(
            llm=SimpleNamespace(client=SimpleNamespace(_client=client))
        )
        with extraction.observe_extraction_responses(store) as responses:
            assert client.post("http://127.0.0.1/api/chat").json() == body
        [observed] = responses
        summary = observed.summary()
        assert summary["finish"] == "length"
        assert summary["schema_valid"] is None
        assert (
            summary["input_tokens"],
            summary["generated_tokens"],
        ) == expected
        assert not client.event_hooks["response"]


@pytest.mark.parametrize("status", [200, 429])
@pytest.mark.parametrize("include_request", [False, True])
def test_observes_only_the_opted_in_request_body(
    status: int, include_request: bool
) -> None:
    """Keep the same provider response and retain request evidence on opt-in."""
    body = b'{"messages":[{"role":"user","content":"Follow-up turn"}]}'
    native_content = '{"memory": []}'
    response_content = json.dumps(
        {"message": {"content": native_content}}
    ).encode()
    with Client(
        transport=MockTransport(
            lambda _: Response(status, content=response_content)
        )
    ) as client:
        store = SimpleNamespace(
            llm=SimpleNamespace(client=SimpleNamespace(_client=client))
        )
        with extraction.observe_extraction_responses(
            store, include_request=include_request
        ) as evidence:
            response = client.post("http://127.0.0.1/api/chat", content=body)
        [reply] = evidence
        assert response.status_code == reply.http_status == status
        assert response.content == response_content
        assert reply.request == (body if include_request else None)
        assert reply.content == (native_content if status == 200 else None)
        assert not client.event_hooks["response"]


def test_preserves_a_write_when_the_native_call_later_raises(
    tmp_path: Path,
) -> None:
    """Retain a confirmed native write and propagate the original exception."""
    history, task = _workload()
    path = tmp_path / "report.json"
    original_error = RuntimeError("SQLite write failed")

    def ingest(
        _store: Memory, _collection: str, sample: History, collector: Collector
    ) -> None:
        collector.offer(
            {
                "kind": "mutation",
                "native_id": "written",
                "text": "Persisted fact",
            },
            sample.sessions[0].session_id,
        )
        raise original_error

    with (
        patch.object(extraction, "ingest", ingest),
        patch.object(
            extraction,
            "observe_extraction_responses",
            return_value=nullcontext([]),
        ),
        pytest.raises(RuntimeError) as raised,
    ):
        extraction.probe_extraction(
            object(), "collection", history, task, {}, path
        )

    report = json.loads(path.read_text(encoding="utf-8"))
    assert raised.value is original_error
    assert report["expected_session_ids"] == ["first", "second"]
    assert report["response_counts_match"] is False
    assert report["sessions"] == [
        {
            "session_id": "first",
            "responses": [],
            "confirmed_writes": {"written": "Persisted fact"},
        }
    ]


def test_retains_the_attempt_when_observer_setup_fails(tmp_path: Path) -> None:
    """Keep an incomplete report even when observation fails before native ingestion."""
    history, task = _workload()
    path = tmp_path / "report.json"
    with (
        patch.object(
            extraction,
            "observe_extraction_responses",
            side_effect=KeyboardInterrupt,
        ),
        pytest.raises(KeyboardInterrupt),
    ):
        extraction.probe_extraction(
            object(), "collection", history, task, {}, path
        )

    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["response_counts_match"] is False
    assert report["expected_session_ids"] == ["first", "second"]
    assert report["sessions"] == [
        {"session_id": "first", "responses": [], "confirmed_writes": {}}
    ]


def test_records_a_write_gap_and_continues_after_an_unobserved_reply(
    tmp_path: Path,
) -> None:
    """Keep later sessions visible and fail incomplete write observation."""
    history, task = _workload()
    path = tmp_path / "report.json"

    def ingest(
        _store: Memory, _collection: str, sample: History, collector: Collector
    ) -> tuple[dict[str, tuple[str, str]], int]:
        session_id = sample.sessions[0].session_id
        text = "x" * (64 * 1024) if session_id == "first" else "Observed fact"
        collector.offer(
            {"kind": "mutation", "native_id": session_id, "text": text},
            session_id,
        )
        return {}, 1

    response = extraction.ExtractionResponse(200, "stop", '{"memory": []}')
    with (
        patch.object(extraction, "ingest", ingest),
        patch.object(
            extraction,
            "observe_extraction_responses",
            side_effect=[nullcontext([]), nullcontext([response])],
        ),
        pytest.raises(ValueError, match="write observation coverage"),
    ):
        extraction.probe_extraction(
            object(), "collection", history, task, {}, path
        )

    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["capture_drained"] is True
    assert report["dropped_observations"] == 1
    assert report["response_counts_match"] is False
    first, second = report["sessions"]
    assert first["confirmed_writes"] == {} and first["responses"] == []
    assert second["confirmed_writes"] == {"second": "Observed fact"}

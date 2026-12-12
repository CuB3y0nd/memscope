"""Exercise content framing at the SDK's observation boundary."""

import hashlib
import json
import threading
from typing import Any

from memscope.capture.collector import Collector
from memscope.capture.task import TaskEvidence
from memscope.configuration import ExecutionSource, Source

_EXECUTION = ExecutionSource(Source("execution", ""), True, True, True)


def _decode(
    batches: list[bytes], event_id: str, field: str
) -> tuple[dict[str, Any], str]:
    """Reassemble a field and verify its order, ownership, and wire bounds."""
    manifest: dict[str, Any] = {}
    chunks: list[str] = []
    for body in batches:
        assert len(body) <= 64 * 1024
        batch = json.loads(body)
        for item in batch.get("contents", []):
            if item["event_id"] != event_id or item["field"] != field:
                continue
            if item["kind"] == "manifest":
                assert not manifest
                assert batch["events"][0]["event_id"] == event_id
                manifest = item
            else:
                assert manifest and batch["events"] == []
                assert item["index"] == len(chunks)
                assert 0 < len(item["text"].encode()) <= 8192
                chunks.append(item["text"])
    return manifest, "".join(chunks)


def test_preserves_large_context_and_structured_output_across_batches() -> None:
    """Retain full UTF-8 context and a frozen JSON result past one batch."""
    batches: list[bytes] = []

    def send(body: bytes) -> bool:
        batches.append(body)
        return True

    fragment = '测🧪文\n"\\' * 7300
    original = {"answer": fragment, "nested": [None, True, {"count": 42}]}
    output: dict[str, object] = dict(original)
    collector = Collector(send, capacity=64)
    try:
        task = TaskEvidence(collector, _EXECUTION, "session")
        context_id = task.context("llm", fragment, fragment, [])
        output_id = task.result("completed", output)
        output["answer"] = "changed after the capture returned"
    finally:
        assert collector.close()

    assert context_id and output_id
    context_manifest, context_text = _decode(
        batches, context_id, "model_request"
    )
    output_manifest, output_text = _decode(batches, output_id, "task_output")
    assert context_text == fragment
    response_manifest, response_text = _decode(
        batches, context_id, "model_response"
    )
    assert response_text == fragment
    assert json.loads(output_text) == original
    for manifest, text in (
        (context_manifest, context_text),
        (response_manifest, response_text),
        (output_manifest, output_text),
    ):
        data = text.encode()
        assert manifest["complete"] is True
        assert manifest["chunks"] > 8
        assert int(manifest["byte_length"]) == len(data) > 64 * 1024
        assert manifest["sha256"] == hashlib.sha256(data).hexdigest()
    events = [
        event["payload"]
        for body in batches
        for event in json.loads(body)["events"]
    ]
    assert [event["kind"] for event in events] == ["context_use", "task_result"]
    assert (
        events[0]["request"]
        == events[0]["response"]
        == {"status": "not_captured"}
    )
    assert events[1]["output"] is None
    assert events[1]["outcome"] == "completed"


def test_queue_pressure_keeps_owner_and_marks_incomplete_content() -> None:
    """Report which captured prefix fits without blocking the original task."""
    ready = threading.Event()
    release = threading.Event()
    batches: list[bytes] = []

    def send(body: bytes) -> bool:
        if not batches:
            ready.set()
            if not release.wait(3):
                return False
        batches.append(body)
        return True

    collector = Collector(send, capacity=3)
    fragment = "🧪" * 22_000
    try:
        other_task = TaskEvidence(collector, _EXECUTION, "other")
        assert other_task.start("hold the exporter", None, None)
        assert ready.wait(3)
        task = TaskEvidence(collector, _EXECUTION, "session")
        result_id = task.result("completed", {"answer": fragment})
        assert result_id
        assert not batches
    finally:
        release.set()
        assert collector.close()

    manifest, kept = _decode(batches, result_id, "task_output")
    expected = json.dumps(
        {"answer": fragment}, ensure_ascii=False, separators=(",", ":")
    )
    assert manifest["complete"] is False
    assert manifest["chunks"] == 3
    assert expected.startswith(kept)
    assert 0 < len(kept.encode()) < int(manifest["byte_length"])
    assert all(not json.loads(body).get("gaps") for body in batches)

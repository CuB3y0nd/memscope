"""Exercise the verifier's local evidence output through its command line."""

import json
import runpy
import sys
import urllib.request
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest

VERIFIER = Path(__file__).resolve().parents[2] / "tools" / "verify_trace.py"
EXPORTER = VERIFIER.with_name("export_journal.py")


@pytest.mark.parametrize("journal_slot", [0, 1])
def test_verifier_resolves_the_exact_recall_slot_without_a_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, journal_slot: int
) -> None:
    """Verify the submitted fragment without inferring a native version."""
    output = "Known response"
    text = "One native hit"
    trace = tmp_path / "trace.json"
    trace.write_text(
        json.dumps(
            {
                "backend_source_id": "backend",
                "execution_source_id": "execution",
                "run_id": "task",
                "session_id": "session",
                "journal_delivery_confirmed": True,
                "context_use": [
                    {
                        "recall_position": 0,
                        "native_id": "point",
                        "text": text,
                    }
                ],
                "retrieval_event_id": "recall",
                "output": output,
                "model_requests": [
                    {"context_event_id": "request", "tool_results": []}
                ],
            }
        ),
        encoding="utf-8",
    )
    hit = {"native_id": "point", "text": text, "native_revision": None}
    responses = {
        "/v1/events/backend/recall": {
            "source_id": "backend",
            "recall_versions": [None, None],
            "observation": {
                "session_id": "session",
                "run_id": "task",
                "payload": {"kind": "retrieval", "hits": [hit, hit]},
            },
        },
        "/v1/runs/execution/task": {
            "source_id": "execution",
            "run_id": "task",
            "session_id": "session",
            "contexts": [
                {
                    "event_id": "request",
                    "memories": [
                        {
                            "injected": {"status": "available", "text": text},
                            "sources": [
                                {
                                    "source_id": "backend",
                                    "event_id": "recall",
                                    "position": journal_slot,
                                    "version_id": None,
                                }
                            ],
                        }
                    ],
                }
            ],
            "tools": [],
            "result": {"outcome": "completed", "output": output},
        },
    }

    class Journal:
        def open(
            self, request: urllib.request.Request, *, timeout: int
        ) -> BytesIO:
            return BytesIO(json.dumps(responses[request.selector]).encode())

    monkeypatch.syspath_prepend(str(VERIFIER.parent))
    monkeypatch.setenv("MEMSCOPE_READ_TOKEN", "test-read-token")
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Journal())
    monkeypatch.setattr(sys, "argv", [str(VERIFIER), str(trace)])
    if journal_slot == 0:
        runpy.run_path(str(VERIFIER), run_name="__main__")
    else:
        with pytest.raises(SystemExit, match="verify the recorded recall slot"):
            runpy.run_path(str(VERIFIER), run_name="__main__")


@pytest.mark.parametrize(
    "change",
    [
        None,
        "attached",
        "partial",
        "missing",
        "failed",
        "submitted",
        "unknown_id",
    ],
)
def test_tool_verifier_checks_recorded_and_submitted_results(
    monkeypatch: pytest.MonkeyPatch, change: str | None
) -> None:
    """Require complete tool evidence for every occurrence of repeated text."""
    monkeypatch.syspath_prepend(str(VERIFIER.parent))
    verify = runpy.run_path(str(VERIFIER))["_verify_tool_results"]
    output = (
        "Actual output" if change not in ("attached", "partial") else "é" * 2400
    )
    tool_result = {"name": "fixture", "content": output}
    attachment_requests: list[str] = []
    operation: dict[str, object] = {
        "tool_name": "fixture",
        "status": "returned",
        "output": {"status": "available", "text": output},
    }
    message = {
        "role": "tool",
        "content": output,
    }
    names = ("call-one", "call-two")
    messages: list[dict[str, object]] = [
        {
            "role": "assistant",
            "tool_calls": [
                {"id": name, "function": {"name": "fixture"}} for name in names
            ],
        },
    ]
    for name in names:
        messages.append({**message, "tool_call_id": name})
    operations = [operation, operation]
    if change in ("attached", "partial"):
        operations[1] = {
            **operation,
            "event_id": "actual-operation",
            "output": {"status": "not_captured"},
            "contents": [
                {
                    "field": "tool_output",
                    "status": "available"
                    if change == "attached"
                    else "partial",
                    "chunks": 2,
                    "received": 2 if change == "attached" else 1,
                    "byte_length": str(len(output.encode())),
                }
            ],
        }
    elif change == "missing":
        operations.pop()
    elif change == "failed":
        operations[1] = {**operation, "status": "failed"}
    elif change == "submitted":
        messages[2] = {**messages[2], "content": "Different text"}
    elif change == "unknown_id":
        messages[2] = {**messages[2], "tool_call_id": "wrong-call"}
    run = {
        "tools_truncated": False,
        "tools": operations,
        "contexts": [
            {
                "event_id": "context",
                "request": {
                    "status": "available",
                    "text": json.dumps({"messages": messages}),
                },
            }
        ],
    }
    requests = [
        {
            "context_event_id": "context",
            "tool_results": [tool_result, tool_result],
        }
    ]

    def get(path: str) -> dict[str, object]:
        assert change == "attached"
        attachment_requests.append(path)
        prefix = "events/execution/actual-operation/content/tool_output/"
        assert path.startswith(prefix)
        index = int(path.removeprefix(prefix))
        return {
            "text": output[index * 1200 : (index + 1) * 1200],
            "index": index,
        }

    if change in (None, "attached"):
        verify(get, "execution", run, requests)
        assert len(attachment_requests) == (2 if change == "attached" else 0)
    else:
        match = (
            "submitted request"
            if change in ("submitted", "unknown_id")
            else "recorded operations"
        )
        with pytest.raises(SystemExit, match=match):
            verify(get, "execution", run, requests)


@pytest.mark.parametrize(
    ("command", "has_run", "trace_status"),
    [
        (VERIFIER, True, "complete"),
        (VERIFIER, False, "complete"),
        (EXPORTER, True, "complete"),
        (EXPORTER, False, "missing"),
        (EXPORTER, False, "truncated"),
    ],
)
def test_journal_output_keeps_all_pages_when_context_is_unverified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: Path,
    has_run: bool,
    trace_status: str,
) -> None:
    """Keep recorded events even if the selected memory cannot be verified."""
    trace = tmp_path / "trace.json"
    if trace_status == "complete":
        trace.write_text(
            json.dumps(
                {
                    "backend_source_id": "memory",
                    "execution_source_id": "execution",
                    "run_id": "task",
                    "journal_delivery_confirmed": True,
                    "context_use": [],
                    "retrieval_event_id": None,
                }
            ),
            encoding="utf-8",
        )
    elif trace_status == "truncated":
        trace.write_text('{"backend_source_id":', encoding="utf-8")
    output = tmp_path / "journal.json"
    newest = {"source_id": "execution", "position": "8"}
    oldest = {"source_id": "memory", "position": "3"}
    run = (
        {"source_id": "execution", "run_id": "task", "contexts": []}
        if has_run
        else None
    )
    coverage: dict[str, dict[str, object]] = {
        source: {
            "source_id": source,
            "through": "8",
            "status": "unknown",
            "gaps": [],
            "truncated": False,
        }
        for source in ("memory", "execution")
    }
    responses = {
        "/v1/runs/execution/task?through=8": run,
        **{
            f"/v1/sources/{source}/coverage?through=8": report
            for source, report in coverage.items()
        },
        "/v1/events?include_runs=true&limit=100": {
            "through": "8",
            "events": [newest],
            "next_cursor": "opaque+/=",
        },
        "/v1/events?include_runs=true&limit=100&after=opaque%2B%2F%3D": {
            "through": "8",
            "events": [oldest],
            "next_cursor": None,
        },
    }

    class Journal:
        def open(
            self, request: urllib.request.Request, *, timeout: int
        ) -> BytesIO:
            assert (
                request.get_header("Authorization") == "Bearer test-read-token"
            )
            if trace_status != "complete":
                assert not request.selector.startswith("/v1/runs/")
            response = responses[request.selector]
            if response is None:
                raise HTTPError(
                    request.full_url, 404, "Not Found", Message(), None
                )
            return BytesIO(json.dumps(response).encode())

    monkeypatch.syspath_prepend(str(command.parent))
    monkeypatch.setenv("MEMSCOPE_READ_TOKEN", "test-read-token")
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Journal())

    if command == EXPORTER:
        registration = tmp_path / "registration.json"
        registration.write_text(
            '{"backend": {"id": "memory"}, "execution": {"id": "execution"}}',
            encoding="utf-8",
        )
        monkeypatch.setattr(
            sys,
            "argv",
            [
                str(command),
                str(registration),
                str(trace),
                str(output),
                "--port",
                "5700",
            ],
        )
        runpy.run_path(str(command), run_name="__main__")
    else:
        monkeypatch.setattr(
            sys,
            "argv",
            [str(command), str(trace), "--journal-output", str(output)],
        )
        message = (
            "recall event was not queued"
            if has_run
            else "no context or result for the replay"
        )
        with pytest.raises(SystemExit, match=message):
            runpy.run_path(str(command), run_name="__main__")

    assert json.loads(output.read_text(encoding="utf-8")) == {
        "through": "8",
        "events": [newest, oldest],
        "run": run,
        "capture_coverage": coverage,
    }

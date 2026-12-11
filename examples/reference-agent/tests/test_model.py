"""Check the actual request from the pinned Ollama adapter."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import pytest
from httpx import Request
from replay.model.answer import answer_question
from replay.model.evidence import observe_request


@pytest.fixture(autouse=True)
def local_client_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the Ollama library's import-time client independent of host proxies."""
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")


@contextmanager
def model_endpoint(
    *responses: dict[str, object], status: int = 200
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Serve scripted Ollama responses and retain the actual requests."""
    requests: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(
                self.rfile.read(int(self.headers["Content-Length"]))
            )
            response = json.dumps(responses[len(requests)]).encode()
            requests.append(request)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as endpoint:
        thread = Thread(
            target=endpoint.serve_forever, kwargs={"poll_interval": 0.01}
        )
        thread.start()
        try:
            yield f"http://127.0.0.1:{endpoint.server_port}", requests
        finally:
            endpoint.shutdown()
            thread.join()


def test_direct_control_submits_the_original_context_and_schema() -> None:
    """Check the control payload and its structured output."""
    observed: list[str | None] = []
    with model_endpoint(
        {
            "model": "local-model",
            "message": {"role": "assistant", "content": '{"answer":"eight"}'},
            "done": True,
        }
    ) as (url, requests):
        trace = answer_question(
            url,
            "How many meals were there?",
            'Stored note — "eight meals".',
            on_context=observed.append,
            question_date=date(2022, 4, 4),
        )
    [request] = requests
    assert json.loads(request["messages"][-1]["content"]) == {
        "question": "How many meals were there?",
        "question_date": "2022-04-04",
        "memory_context": 'Stored note — "eight meals".',
    }
    assert request["format"]["properties"]["answer"]["type"] == "string"
    assert request["stream"] is False
    assert not request.get("tools")
    assert trace.fragment == observed[0] == 'Stored note — "eight meals".'
    assert trace.model == "local-model"
    assert trace.output.answer == "eight"


def test_tool_failure_receipt_reaches_the_next_request_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Forward one Worker failure without rewriting the native result."""
    calls: list[str] = []
    worker = tmp_path / "worker.sock"
    result = '{"status":"exited","exit_code":7,"stdout":"","stderr":"","truncated":false}'

    def execute(path: Path, command: str) -> str:
        assert path == worker
        calls.append(command)
        return result

    monkeypatch.setattr("replay.tools.bash.execute", execute)
    observed: list[str | None] = []
    with model_endpoint(
        {
            "message": {
                "role": "assistant",
                "tool_calls": [
                    {
                        "function": {
                            "name": "bash",
                            "arguments": {"command": "exit 7"},
                        }
                    }
                ],
            },
            "done": True,
        },
        {
            "message": {
                "role": "assistant",
                "content": '{"answer":"It failed."}',
            },
            "done": True,
        },
    ) as (url, requests):
        trace = answer_question(
            url,
            "Run the test.",
            "Original context.",
            on_context=observed.append,
            worker=worker,
        )
    assert len(requests) == 2
    assert calls == ["exit 7"]
    assert observed == ["Original context.", "Original context."]
    [initial, followup] = trace.requests
    assert initial["memory_context"] == "Original context."
    assert initial["tool_results"] == []
    assert followup["memory_context"] == "Original context."
    assert followup["tool_results"] == trace.tool_results
    call_id = trace.tool_results[0]["call_id"]
    assert call_id
    assert json.loads(trace.tool_results[0]["content"]) == {
        "call_id": call_id,
        "receipt": json.loads(result),
    }
    assert trace.output.answer == "It failed."


def test_provider_and_observer_failure_preserve_native_error() -> None:
    """Keep the provider error when the evidence callback raises."""
    from ollama import ResponseError

    observed: list[str | None] = []

    def capture(fragment: str | None) -> None:
        observed.append(fragment)
        raise ValueError("observer failed")

    with (
        model_endpoint({"error": "model unavailable"}, status=503) as (
            url,
            requests,
        ),
        pytest.raises(ResponseError, match="model unavailable"),
    ):
        answer_question(
            url, "What did the note say?", "Confirmed.", on_context=capture
        )
    assert observed == ["Confirmed."]
    assert len(requests) == 1


@pytest.mark.parametrize(
    "body", (b"{", b'{"messages":[]}', b'{"messages":[1,{}]}')
)
def test_unavailable_context_stays_unknown(body: bytes) -> None:
    """Leave unavailable or malformed payloads unattributed."""
    request = Request("POST", "http://127.0.0.1:11434/api/chat", content=body)
    assert observe_request(request) == {
        "memory_context": None,
        "tool_results": [],
    }

"""Check real requests and failures at the pinned Ollama boundary."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

import pytest
from replay.model.answer import (
    AnswerError,
    ToolStatus,
    answer_question,
    open_model,
)
from replay.model.context import RequestContext
from replay.tools.calculator import CalculationError


@pytest.fixture(autouse=True)
def local_client_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the Ollama package's import independent of host proxies."""
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")


@contextmanager
def model_endpoint(
    *responses: dict[str, object], status: int = 200
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Serve scripted Ollama responses while retaining actual wire requests."""
    requests: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(
                self.rfile.read(int(self.headers["Content-Length"]))
            )
            request["authorization_header"] = self.headers.get("Authorization")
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


def tool_response(operation: str, values: list[int]) -> dict[str, object]:
    """Provide a normal Ollama function call returned by the model."""
    return {
        "model": "local-model",
        "message": {
            "role": "assistant",
            "tool_calls": [
                {
                    "function": {
                        "name": "calculate",
                        "arguments": {"operation": operation, "values": values},
                    },
                }
            ],
        },
        "done": True,
    }


def test_direct_call_uses_actual_question_memory_and_supplied_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Observe exact text and placement without forcing an answer schema."""
    monkeypatch.setenv("OLLAMA_API_KEY", "unrelated-account-key")
    memory = 'Stored note — "eight meals".'
    spans: list[tuple[int, tuple[int, int]]] = []

    @contextmanager
    def observe(context: RequestContext) -> Iterator[None]:
        assert context.memory_span is not None
        spans.append(context.memory_span)
        yield

    with (
        model_endpoint(
            {
                "model": "local-model",
                "message": {"role": "assistant", "content": "Eight meals."},
                "done": True,
            }
        ) as (url, requests),
        open_model(url) as model,
    ):
        trace = answer_question(
            model,
            "How many meals were there?",
            memory,
            observe_context=observe,
            reference_date=date(2022, 4, 4),
        )
    [request] = requests
    [(message_index, (start, end))] = spans
    assert request["messages"][message_index]["content"][start:end] == memory
    assert request["messages"][-1]["content"] == (
        "Business reference date: 2022-04-04\nHow many meals were there?"
    )
    assert not request.get("format")
    assert not request.get("tools")
    assert request["stream"] is False
    assert request["authorization_header"] is None
    assert trace.requests[0]["memory_context"] == memory
    assert trace.model == "local-model"
    assert trace.output == {"answer": "Eight meals."}


def test_calculator_result_reaches_the_next_real_request_once() -> None:
    """A native calculation is observed and returned to the model once."""
    observed: list[tuple[dict[str, object], str | None, ToolStatus]] = []

    def observe(
        arguments: dict[str, object], result: str | None, status: ToolStatus
    ) -> None:
        observed.append((arguments, result, status))

    with (
        model_endpoint(
            tool_response("add", [3, 5]),
            {
                "model": "local-model",
                "message": {"role": "assistant", "content": "The sum is 8."},
                "done": True,
            },
        ) as (url, requests),
        open_model(url) as model,
    ):
        trace = answer_question(
            model,
            "What is the sum?",
            "The requested values were 3 and 5.",
            calculator=True,
            observe_tool=observe,
        )
    assert observed == [
        ({"operation": "add", "values": [3, 5]}, "8", "returned")
    ]
    initial, followup = requests
    assert initial["tools"][0]["function"]["name"] == "calculate"
    assert followup["messages"][-1]["role"] == "tool"
    receipt = json.loads(followup["messages"][-1]["content"])
    assert receipt == {
        "call_id": trace.tool_results[0]["call_id"],
        "value": "8",
    }
    assert trace.output == {"answer": "The sum is 8."}
    assert trace.requests[0]["tool_results"] == []
    assert trace.requests[1]["tool_results"] == trace.tool_results


def test_bad_calculation_records_failure_and_stops_at_real_boundary() -> None:
    """An impossible calculation produces no fake model answer."""
    observed: list[ToolStatus] = []

    def observe(
        _arguments: dict[str, object], _result: str | None, status: ToolStatus
    ) -> None:
        observed.append(status)

    with (
        model_endpoint(tool_response("divide", [3, 0])) as (url, requests),
        open_model(url) as model,
        pytest.raises(CalculationError),
    ):
        answer_question(
            model,
            "Calculate this.",
            None,
            calculator=True,
            observe_tool=observe,
        )
    assert len(requests) == 1
    assert observed == ["failed"]


def test_repeated_tools_stop_at_the_actual_call_budget() -> None:
    """The fourth request is never sent when the tool budget is exhausted."""
    response = tool_response("sum", [3, 5])
    with (
        model_endpoint(response, response, response) as (url, requests),
        open_model(url) as model,
        pytest.raises(AnswerError, match="tool requests"),
    ):
        answer_question(model, "Calculate this.", None, calculator=True)
    assert len(requests) == 3


def test_model_failure_propagates_after_one_call() -> None:
    """Keep the actual provider error and avoid fabricating a response."""
    from ollama import ResponseError

    with (
        model_endpoint({"error": "model unavailable"}, status=503) as (
            url,
            requests,
        ),
        open_model(url) as model,
        pytest.raises(ResponseError, match="model unavailable"),
    ):
        answer_question(model, "What did the note say?", "Confirmed.")
    assert len(requests) == 1

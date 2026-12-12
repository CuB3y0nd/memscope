"""Run a bounded answer and calculator loop through the real Ollama client."""

import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import (
    AbstractContextManager,
    closing,
    contextmanager,
    nullcontext,
)
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Literal, TypedDict

from httpx import HTTPTransport, Request

from replay.model.context import RequestContext, build_context
from replay.profile import PROFILE
from replay.tools.calculator import CALCULATOR, CalculationError, calculate

if TYPE_CHECKING:
    from ollama import Client, Message

MODEL = PROFILE["answer"]["tag"]
_MAX_TOOLS = 2
_MAX_SECONDS = 75
_MAX_ANSWER_BYTES = 16 * 1024

type ToolStatus = Literal["returned", "failed"]
type ToolObserver = Callable[[dict[str, object], str | None, ToolStatus], None]
type ContextObserver = Callable[
    [RequestContext], AbstractContextManager[object]
]


class ToolResult(TypedDict):
    """One actual calculator result and its application-local identity."""

    call_id: str
    content: str


class ModelRequest(TypedDict):
    """What the application actually passed to one completed client call."""

    memory_context: str | None
    tool_results: list[ToolResult]


@dataclass(frozen=True)
class AnswerTrace:
    """The real business output and its bounded model/tool history."""

    model: str
    output: dict[str, object]
    requests: list[ModelRequest]
    tool_results: list[ToolResult]


class AnswerError(RuntimeError):
    """The application could not produce an answer within the accepted profile."""


@contextmanager
def open_model(
    ollama_url: str, *, model_socket: Path | None = None
) -> Iterator[Client]:
    """Open the normal model client with bounded timeouts and an owned lifetime.

    Args:
        ollama_url: The approved model origin configured for this Target.
        model_socket: An optional existing trusted gateway transport.

    Yields:
        The Ollama client that submits all requests on the chosen transport.
    """
    from ollama import Client

    transport = HTTPTransport(uds=str(model_socket)) if model_socket else None
    with closing(
        Client(
            host=ollama_url,
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            timeout=20,
            event_hooks={"request": [_local_request]},
        )
    ) as client:
        yield client


def _local_request(request: Request) -> None:
    """Keep the local client from forwarding a host Ollama account key."""
    request.headers.pop("Authorization", None)


def answer_question(
    model: Client,
    question: str,
    memory: str | None,
    *,
    reference_date: date | None = None,
    calculator: bool = False,
    observe_context: ContextObserver | None = None,
    observe_tool: ToolObserver | None = None,
) -> AnswerTrace:
    """Answer through the original client with bounded deterministic tools.

    Args:
        model: Existing real client selected by the Target.
        question: The application's actual question.
        memory: The selected native recall text, when available.
        reference_date: An explicit calendar date supplied to this task.
        calculator: Whether the frozen application profile permits calculations.
        observe_context: SDK scope supplying the placement of actual memory text.
        observe_tool: SDK observer for an actual calculation and its result.

    Returns:
        The actual final response, without an invented answer on exhaustion.

    Raises:
        AnswerError: A response is missing, truncated, or exceeds the profile.
        CalculationError: The requested calculation cannot actually run.
    """
    context = build_context(
        question, memory, reference_date, calculator=calculator
    )
    requests: list[ModelRequest] = []
    results: list[ToolResult] = []
    deadline = monotonic() + _MAX_SECONDS
    for _ in range(_MAX_TOOLS + 1):
        _enforce_deadline(deadline)
        with observe_context(context) if observe_context else nullcontext():
            response = model.chat(
                model=MODEL,
                messages=context.messages,
                options=PROFILE["answer"]["options"],
                tools=[CALCULATOR] if calculator else None,
                stream=False,
                think=False,
            )
        _enforce_deadline(deadline)
        requests.append(
            {"memory_context": memory, "tool_results": list(results)}
        )
        if response.done is not True:
            raise AnswerError("Model did not return a terminal response")
        message = response.message
        calls = message.tool_calls
        if response.done_reason == "length":
            raise AnswerError("Model output reached its generation limit")
        if not calls:
            answer = message.content
            if (
                not answer
                or not answer.strip()
                or len(answer.encode()) > _MAX_ANSWER_BYTES
            ):
                raise AnswerError("Model did not return a bounded final answer")
            return AnswerTrace(
                response.model or MODEL, {"answer": answer}, requests, results
            )
        if not calculator or len(calls) + len(results) > _MAX_TOOLS:
            raise AnswerError(
                "Model tool requests exceed the permitted profile"
            )
        context.messages.append(
            {
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    call.model_dump(exclude_none=True) for call in calls
                ],
            }
        )
        for call in calls:
            receipt = _calculate(call, observe_tool)
            results.append(receipt)
            context.messages.append(
                {
                    "role": "tool",
                    "tool_name": "calculate",
                    "content": receipt["content"],
                }
            )
    raise AnswerError("Model step budget exhausted")


def _calculate(
    call: Message.ToolCall, observe: ToolObserver | None
) -> ToolResult:
    """Execute only the declared tool and return its actual materialized result."""
    if call.function.name != "calculate":
        raise AnswerError("Model requested an unregistered tool")
    arguments: dict[str, object] = dict(call.function.arguments)
    try:
        value = calculate(arguments)
    except CalculationError:
        _report_tool(observe, arguments, None, "failed")
        raise
    _report_tool(observe, arguments, value, "returned")
    call_id = uuid.uuid4().hex
    return {
        "call_id": call_id,
        "content": json.dumps(
            {"call_id": call_id, "value": value}, separators=(",", ":")
        ),
    }


def _report_tool(
    observe: ToolObserver | None,
    arguments: dict[str, object],
    result: str | None,
    status: ToolStatus,
) -> None:
    """Preserve the native calculation result even if its observer fails."""
    if observe is not None:
        try:
            observe(arguments, result, status)
        except Exception:
            pass


def _enforce_deadline(deadline: float) -> None:
    """Bound the loop with actual elapsed time, separate from business dates."""
    if monotonic() >= deadline:
        raise AnswerError("Answer deadline exceeded")

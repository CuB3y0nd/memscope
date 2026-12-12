"""Run the bounded answer loop through the real Ollama client."""

from collections.abc import Callable, Iterator
from contextlib import (
    AbstractContextManager,
    closing,
    contextmanager,
    nullcontext,
    suppress,
)
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Literal, TypedDict

from httpx import HTTPTransport, Request

from replay.model.bash import Bash
from replay.model.context import RequestContext, build_context
from replay.profile import PROFILE

if TYPE_CHECKING:
    from ollama import Client, Message

MODEL = PROFILE["answer"]["tag"]
_MAX_BASH_CALLS = 2
_MAX_SECONDS = 75
_MAX_ANSWER_BYTES = 16 * 1024
_MAX_BASH_RESULT_BYTES = 16 * 1024

type ContextObserver = Callable[
    [RequestContext], AbstractContextManager[object]
]
type ToolStatus = Literal["returned", "failed"]
type ToolObserver = Callable[
    [str, dict[str, object], str | None, ToolStatus], None
]


class ToolResult(TypedDict):
    """The tool name and exact text submitted to the model."""

    name: str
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
    bash: Bash | None = None,
    observe_context: ContextObserver | None = None,
    observe_tool: ToolObserver | None = None,
) -> AnswerTrace:
    """Answer through the original client with the optional Bash capability.

    Args:
        model: Existing real client selected by the Target.
        question: The application's actual question.
        memory: The selected native recall text, when available.
        reference_date: An explicit calendar date supplied to this task.
        bash: The approved Bash capability available for this request.
        observe_context: SDK scope supplying the placement of actual memory text.
        observe_tool: Observer for an actual tool invocation and its result.

    Returns:
        The actual final response, without an invented answer on exhaustion.

    Raises:
        AnswerError: A response is missing, truncated, or exceeds the profile.
    """
    context = build_context(question, memory, reference_date)
    tools = [bash.declaration()] if bash is not None else None
    requests: list[ModelRequest] = []
    results: list[ToolResult] = []
    deadline = monotonic() + _MAX_SECONDS
    for _ in range(_MAX_BASH_CALLS + 1):
        _remaining_time(deadline)
        with observe_context(context) if observe_context else nullcontext():
            response = model.chat(
                model=MODEL,
                messages=context.messages,
                options=PROFILE["answer"]["options"],
                tools=tools,
                stream=False,
                think=False,
            )
        _remaining_time(deadline)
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
                response.model or MODEL, {"answer": answer}, requests
            )
        if bash is None or len(calls) + len(results) > _MAX_BASH_CALLS:
            raise AnswerError(
                "Model tool requests exceed the permitted profile"
            )
        if any(call.function.name != bash.name for call in calls):
            raise AnswerError("Model requested an unregistered tool")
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
            result = _invoke_bash(bash, call, observe_tool, deadline)
            results.append({"name": bash.name, "content": result})
            context.messages.append(
                {
                    "role": "tool",
                    "tool_name": bash.name,
                    "content": result,
                }
            )
    raise AnswerError("Model step budget exhausted")


def _invoke_bash(
    bash: Bash,
    call: Message.ToolCall,
    observe: ToolObserver | None,
    deadline: float,
) -> str:
    """Observe the actual text or exception at the granted executor boundary."""
    arguments: dict[str, object] = dict(call.function.arguments)
    remaining = _remaining_time(deadline)
    try:
        result = bash.invoke(arguments, remaining)
    except Exception:
        if observe is not None:
            with suppress(Exception):
                observe(bash.name, arguments, None, "failed")
        raise
    if observe is not None:
        with suppress(Exception):
            observe(bash.name, arguments, result, "returned")
    if len(result.encode()) > _MAX_BASH_RESULT_BYTES:
        raise AnswerError("Tool result exceeds the model input budget")
    return result


def _remaining_time(deadline: float) -> float:
    """Return the actual remaining wall time, separate from business dates."""
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise AnswerError("Answer deadline exceeded")
    return remaining

"""Observe materialized OpenAI Chat Completions without owning its client."""

import json
from collections.abc import Awaitable, Callable
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from typing import Protocol, cast

from memscope.capture.evidence.types import OperationStatus
from memscope.capture.task import SubmittedMemory
from memscope.instrumentation.context import MAX_REQUEST_MESSAGES, ContextHint
from memscope.instrumentation.instances import (
    Placement,
    attach,
    concrete,
    installed,
    native_memory_call,
)
from memscope.instrumentation.scope import TaskScope

_QUALIFIED_VERSION = "3.69.1"
_HTTPX_VERSION = "2.18.1"
_MAX_REQUEST_BYTES = 256 * 1024
_MAX_TOOL_CALLS = 16
_REQUEST_FIELDS = frozenset(
    {
        "model",
        "messages",
        "tools",
        "tool_choice",
        "parallel_tool_calls",
        "response_format",
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "stream",
        "seed",
        "stop",
        "presence_penalty",
        "frequency_penalty",
        "store",
        "reasoning_effort",
    }
)
_MESSAGE_FIELDS = frozenset({"role", "content", "tool_calls", "tool_call_id"})

type _Sender = Callable[..., object]
type _Body = dict[str, object]
type _Receipt = Callable[[SubmittedChat | None, object, OperationStatus], None]


class _Completions(Protocol):
    """The qualified resource's existing completion entry point."""

    create: _Sender


class _Chat(Protocol):
    """The native chat resource that owns the completion entry point."""

    completions: _Completions


class _Transport(Protocol):
    """The pinned HTTP client boundary after request hooks and preparation."""

    _send_single_request: Callable[[object], object]


class _Client(Protocol):
    """The pinned OpenAI client methods used by the per-instance observer."""

    chat: _Chat
    _client: _Transport


@dataclass(frozen=True, slots=True)
class SubmittedChat:
    """Materialized provider request retained only after a transport response."""

    body: _Body
    text: str


@dataclass(frozen=True, slots=True)
class ChatObservation:
    """Request and completion observations scoped to one native operation."""

    finish: _Receipt
    requested: Callable[[_Body], None] | None = None


def supports(value: object) -> bool:
    """Recognize the exact original sync and async clients without importing them."""
    return concrete(value, "openai", "OpenAI") or concrete(
        value, "openai", "AsyncOpenAI"
    )


def qualified_sync_client(value: object) -> bool:
    """Qualify the pinned OpenAI client used by the pinned Mem0 release."""
    return concrete(value, "openai", "OpenAI") and installed(
        "openai", _QUALIFIED_VERSION
    )


@dataclass(slots=True)
class _Call:
    """Keep bounded bytes from one already built native completion request."""

    observation: ChatObservation
    request: SubmittedChat | None = None
    ambiguous: bool = False
    confirmed: bool = False

    def observe(self, request: object) -> None:
        """Inspect only materialized Chat Completions JSON, without reading I/O."""
        if getattr(request, "method", None) != "POST" or not getattr(
            getattr(request, "url", None), "path", ""
        ).endswith("/chat/completions"):
            return
        content = getattr(request, "content", None)
        if not isinstance(content, bytes) or len(content) > _MAX_REQUEST_BYTES:
            self.ambiguous = True
            return
        raw = content.decode("utf-8")
        value = json.loads(raw, object_pairs_hook=_unique_fields)
        if (
            type(value) is not dict
            or value.get("stream", False) is not False
            or (self.request is not None and raw != self.request.text)
        ):
            self.ambiguous = True
            return
        if self.request is None and self.observation.requested is not None:
            self.observation.requested(value)
        self.request = SubmittedChat(value, raw)

    def finish(self, response: object, status: OperationStatus) -> None:
        """Coalesce identical native retry bodies into one operation receipt."""
        with suppress(Exception):
            self.observation.finish(
                self.request if self.confirmed and not self.ambiguous else None,
                response,
                status,
            )


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject ambiguous JSON keys before deriving evidence from the request."""
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Ambiguous provider request")
    return fields


def _call(
    receipt: Callable[[dict[str, object]], ChatObservation | None],
    kwargs: dict[str, object],
) -> _Call | None:
    """Keep observer setup failures local to capture."""
    with suppress(Exception):
        if (record := receipt(kwargs)) is not None:
            return _Call(record)
    return None


def observe_chat(
    client: object,
    marker: Placement,
    receipt: Callable[[dict[str, object]], ChatObservation | None],
) -> bool:
    """Attach one observer to a locally qualified instance's completion calls.

    Capture the HTTP request after native preparation and request hooks, once
    the transport has returned a response. A local failure before sending
    cannot establish submitted context.
    The native completion method runs exactly once and keeps its result,
    exceptions, cancellations, retries, and lazy response handling.
    """
    if not installed("httpx2", _HTTPX_VERSION):
        return False
    from httpx2 import AsyncClient, Client

    native = cast(_Client, client)
    transport = native._client
    async_client = concrete(client, "openai", "AsyncOpenAI")
    send = transport._send_single_request
    expected = (
        AsyncClient._send_single_request
        if async_client
        else Client._send_single_request
    )
    if getattr(send, "__func__", None) is not expected:
        return False
    resource = native.chat.completions
    create = resource.create
    current: ContextVar[_Call | None] = ContextVar(
        "memscope_openai_completion", default=None
    )

    def observe_request(request: object) -> _Call | None:
        call = current.get()
        if call is not None:
            try:
                call.observe(request)
            except Exception:
                call.ambiguous = True
        return call

    if async_client:
        native_async = cast("Callable[..., Awaitable[object]]", create)
        send_async = cast("Callable[[object], Awaitable[object]]", send)

        @wraps(send)
        async def submitted_async(request: object) -> object:
            call = observe_request(request)
            response = await send_async(request)
            if call is not None:
                call.confirmed = True
            return response

        @wraps(create)
        async def create_async(*args: object, **kwargs: object) -> object:
            call = _call(receipt, kwargs)
            token = current.set(call)
            try:
                response = await native_async(*args, **kwargs)
            except BaseException as error:
                if call is not None:
                    call.finish(None, _failure(error))
                raise
            else:
                if call is not None:
                    call.finish(response, "returned")
                return response
            finally:
                current.reset(token)

        observed: _Sender = create_async
        submitted: Callable[[object], object] = submitted_async
    else:

        @wraps(send)
        def submitted_sync(request: object) -> object:
            call = observe_request(request)
            response = send(request)
            if call is not None:
                call.confirmed = True
            return response

        @wraps(create)
        def create_sync(*args: object, **kwargs: object) -> object:
            call = _call(receipt, kwargs)
            token = current.set(call)
            try:
                response = create(*args, **kwargs)
            except BaseException as error:
                if call is not None:
                    call.finish(None, _failure(error))
                raise
            else:
                if call is not None:
                    call.finish(response, "returned")
                return response
            finally:
                current.reset(token)

        observed = create_sync
        submitted = submitted_sync

    attach(resource, marker, {"create": observed})
    attach(transport, marker, {"_send_single_request": submitted})
    attach(client, marker, {})
    return True


def _failure(error: BaseException) -> OperationStatus:
    """Distinguish termination of the original client call from an error."""
    from asyncio import CancelledError

    return (
        "cancelled"
        if isinstance(error, (CancelledError, KeyboardInterrupt))
        else "failed"
    )


def response_message(result: object) -> tuple[dict[str, object] | None, bool]:
    """Read one materialized choice without unwrapping lazy or raw responses."""
    if not concrete(
        result, "openai.types.chat.chat_completion", "ChatCompletion"
    ):
        return None, False
    choices = vars(result).get("choices")
    if type(choices) is not list or len(choices) != 1:
        return None, False
    choice = vars(choices[0])
    message = choice.get("message")
    return (
        vars(message) if message is not None else None,
        choice.get("finish_reason") == "length",
    )


def instrument(
    client: object,
    marker: Placement,
    current: ContextVar[TaskScope | None],
    context_hint: ContextVar[tuple[TaskScope, ContextHint] | None],
    can_attribute: Callable[[], bool],
) -> bool:
    """Bind materialized chat requests to the active authorized Task Scope."""
    if not installed("openai", _QUALIFIED_VERSION):
        return False

    def capture(arguments: _Body) -> ChatObservation | None:
        if (native := native_memory_call.get()) is not None:
            native()
            return None
        scope = current.get()
        if (
            scope is None
            or not scope._active
            or scope._evidence is None
            or not can_attribute()
        ):
            return None
        if arguments.get("stream", False) is True:
            scope._gap()
            return None
        declared = context_hint.get()
        hint = (
            declared[1]
            if declared is not None and declared[0] is scope
            else None
        )
        memories: list[SubmittedMemory] = []
        complete = False
        permitted = False

        def observe(body: _Body) -> None:
            nonlocal memories, complete, permitted
            permitted = permitted_text_request(body)
            if permitted and hint is not None:
                memories, complete = scope._submitted_memories(
                    hint, arguments.get("messages"), body.get("messages")
                )

        def record(
            request: SubmittedChat | None,
            result: object,
            status: OperationStatus,
        ) -> None:
            if request is None:
                scope._gap()
                return
            body = request.body
            scope._record_context(
                body.get("model"),
                body if permitted else None,
                _response(result),
                memories,
                complete=complete and not body.get("tools"),
            )

        return ChatObservation(record, observe)

    return observe_chat(client, marker, capture)


def permitted_text_request(body: _Body) -> bool:
    """Retain only known text and function-call request shapes."""
    messages = body.get("messages")
    return (
        not (body.keys() - _REQUEST_FIELDS)
        and type(messages) is list
        and 0 < len(messages) <= MAX_REQUEST_MESSAGES
        and all(
            type(message) is dict
            and not (message.keys() - _MESSAGE_FIELDS)
            and (
                type(message.get("content")) is str
                or (
                    message.get("content") is None
                    and message.get("role") == "assistant"
                    and type(message.get("tool_calls")) is list
                )
            )
            for message in messages
        )
    )


def _response(result: object) -> object:
    """Project visible text and materialized function calls."""
    message, truncated = response_message(result)
    if message is None:
        return None
    output: _Body = {}
    if type(content := message.get("content")) is str:
        output["content"] = content
    if truncated:
        # A length stop still carries the actual visible response.
        output["finish_reason"] = "length"
    calls = message.get("tool_calls")
    if type(calls) is list and len(calls) <= _MAX_TOOL_CALLS:
        functions = []
        for call in calls:
            function = vars(call).get("function")
            if function is None:
                continue
            fields = vars(function)
            if (
                type(fields.get("name")) is str
                and type(fields.get("arguments")) is str
            ):
                functions.append(
                    {"name": fields["name"], "arguments": fields["arguments"]}
                )
        if functions:
            output["tool_calls"] = functions
    return output or None

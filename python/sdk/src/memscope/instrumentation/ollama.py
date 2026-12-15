"""Observe actual Ollama request and return boundaries for the locked client."""

import inspect
from collections.abc import Awaitable, Callable
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from typing import Protocol, cast

from memscope.capture.task import SubmittedMemory
from memscope.instrumentation.context import MAX_REQUEST_MESSAGES, ContextHint
from memscope.instrumentation.instances import (
    Placement,
    argument,
    attach,
    concrete,
    installed,
    native_memory_call,
)
from memscope.instrumentation.scope import TaskScope

# Both observation roles rely on this Python client's materialized types.
_QUALIFIED_VERSION = "0.6.5"
_CLIENT_MODULE = "ollama._client"
_MAX_TOOL_CALLS = 16


class _Client(Protocol):
    """Existing methods on the qualified provider instance."""

    def chat(self, *args: object, **kwargs: object) -> object: ...

    def _request_raw(self, *args: object, **kwargs: object) -> object: ...


@dataclass(slots=True)
class _Invocation:
    """Keep one invocation's materialized provider arguments and semantic hint."""

    scope: TaskScope
    hint: ContextHint | None
    messages: object
    request: dict[str, object] | None = None
    response: object = None
    memories: list[SubmittedMemory] = field(default_factory=list)
    complete: bool = False

    def request_started(
        self, args: tuple[object, ...], kwargs: dict[str, object]
    ) -> None:
        """Retain the actual ChatRequest after the provider applies its defaults."""
        value = kwargs.get("json")
        if (
            len(args) >= 2
            and args[0] == "POST"
            and args[1] == "/api/chat"
            and type(value) is dict
        ):
            if self.request is not None:
                self.complete = False
                self.scope._gap()
                return
            self.request = value
            if self.hint is not None:
                self.memories, self.complete = self.scope._submitted_memories(
                    self.hint, self.messages, value.get("messages")
                )

    def finish(self) -> None:
        """Emit evidence only after a known native request was attempted."""
        if self.request is not None:
            messages = self.request.get("messages")
            permitted = _permitted_messages(messages)
            self.scope._record_context(
                self.request.get("model"),
                self.request if permitted else None,
                self.response,
                self.memories,
                complete=self.complete
                and permitted
                and not self.request.get("tools"),
            )


def _permitted_messages(messages: object) -> bool:
    """Keep the complete request only when all its messages have approved data."""
    if type(messages) is not list or len(messages) > MAX_REQUEST_MESSAGES:
        return False
    for message in messages:
        if type(message) is not dict:
            return False
        if set(message) - {
            "role",
            "content",
            "tool_calls",
            "tool_name",
            "thinking",
            "images",
        }:
            return False
        if message.get("thinking") or message.get("images"):
            return False
    return True


def supports(value: object) -> bool:
    """Match supported exact synchronous and asynchronous Ollama clients."""
    return concrete(value, _CLIENT_MODULE, "Client") or concrete(
        value, _CLIENT_MODULE, "AsyncClient"
    )


def qualified_sync_client(value: object) -> bool:
    """Identify a synchronous client eligible for either observation role."""
    return concrete(value, _CLIENT_MODULE, "Client") and installed(
        "ollama", _QUALIFIED_VERSION
    )


def instrument(
    client: object,
    marker: Placement,
    current: ContextVar[TaskScope | None],
    context_hint: ContextVar[tuple[TaskScope, ContextHint] | None],
    can_attribute: Callable[[], bool],
) -> bool:
    """Attach a private request observer to one qualified transport instance."""
    if not installed("ollama", _QUALIFIED_VERSION):
        return False
    # Use the pinned provider's serialized request before HTTPX sends it.
    # The streaming path bypasses this method. Preserve the lazy stream and
    # report a gap instead of claiming the request at generator creation.
    native = cast("_Client", client)
    chat = native.chat
    raw = native._request_raw
    invocation: ContextVar[_Invocation | None] = ContextVar(
        "memscope_model_invocation", default=None
    )

    def active(
        args: tuple[object, ...], kwargs: dict[str, object]
    ) -> _Invocation | None:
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
        if kwargs.get("stream", False) is not False:
            scope._gap()
            return None
        messages = argument(args, kwargs, 1, "messages")
        declaration = context_hint.get()
        hint = (
            declaration[1] if declaration and declaration[0] is scope else None
        )
        return _Invocation(scope, hint, messages)

    if inspect.iscoroutinefunction(chat):

        @wraps(raw)
        async def observe_request(*args: object, **kwargs: object) -> object:
            call = invocation.get()
            if call is not None:
                with suppress(Exception):
                    call.request_started(args, kwargs)
            return await cast("Awaitable[object]", raw(*args, **kwargs))

        @wraps(chat)
        async def observe_chat(*args: object, **kwargs: object) -> object:
            call = active(args, kwargs)
            token = invocation.set(call)
            try:
                result = await chat(*args, **kwargs)
                if call is not None:
                    with suppress(Exception):
                        call.response = _response(result)
                return result
            finally:
                invocation.reset(token)
                if call is not None:
                    with suppress(Exception):
                        call.finish()

        attach(
            client,
            marker,
            {"chat": observe_chat, "_request_raw": observe_request},
        )
        return True

    @wraps(raw)
    def observe_sync_request(*args: object, **kwargs: object) -> object:
        call = invocation.get()
        if call is not None:
            with suppress(Exception):
                call.request_started(args, kwargs)
        return raw(*args, **kwargs)

    @wraps(chat)
    def observe_sync_chat(*args: object, **kwargs: object) -> object:
        call = active(args, kwargs)
        token = invocation.set(call)
        try:
            result = chat(*args, **kwargs)
            if call is not None:
                with suppress(Exception):
                    call.response = _response(result)
            return result
        finally:
            invocation.reset(token)
            if call is not None:
                with suppress(Exception):
                    call.finish()

    attach(
        client,
        marker,
        {"chat": observe_sync_chat, "_request_raw": observe_sync_request},
    )
    return True


def response_message(result: object) -> dict[str, object] | None:
    """Read only a fully materialized native Ollama chat response message."""
    if not concrete(result, "ollama._types", "ChatResponse"):
        return None
    message = vars(result).get("message")
    return (
        vars(message) if concrete(message, "ollama._types", "Message") else None
    )


def _response(result: object) -> dict[str, object] | None:
    """Copy approved content and tool calls from a materialized response."""
    fields = response_message(result)
    if fields is None:
        return None
    content = fields.get("content")
    output: dict[str, object] = (
        {"content": content} if type(content) is str else {}
    )
    calls = fields.get("tool_calls")
    if type(calls) is list and len(calls) <= _MAX_TOOL_CALLS:
        materialized: list[dict[str, object]] = []
        for call in calls:
            if type(call).__module__ != "ollama._types":
                return output
            function = vars(call).get("function")
            if type(function).__module__ != "ollama._types":
                return output
            raw = vars(function)
            if (
                type(raw.get("name")) is not str
                or type(raw.get("arguments")) is not dict
            ):
                return output
            materialized.append(
                {
                    "name": raw["name"],
                    "arguments": raw["arguments"],
                }
            )
        return {**output, "tool_calls": materialized}
    return output

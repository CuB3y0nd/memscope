"""Propagate Task Scope across actual synchronous and asynchronous calls."""

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from contextlib import suppress
from contextvars import ContextVar, Token
from dataclasses import dataclass, field, replace
from functools import wraps
from types import AsyncGeneratorType, GeneratorType, TracebackType
from typing import cast, overload

from memscope.capture.evidence.authentication import TaskAuthentication
from memscope.capture.evidence.fields import bounded_text, task_input_name
from memscope.capture.evidence.time import BusinessTime
from memscope.capture.evidence.types import OperationStatus
from memscope.capture.task import SubmittedMemory, TaskEvidence, TaskOutcome
from memscope.instrumentation.context import ContextHint, RecallEvidence
from memscope.protection import MemoryUsePaused

_MAX_LOCAL_LINKS = 16
_MAX_CONTEXT_IDS = 32


@dataclass(slots=True)
class TaskScope:
    """Observed task context and semantic hooks for existing execution edges."""

    _evidence: TaskEvidence | None
    _result: object = None
    _recalls: list[RecallEvidence] = field(default_factory=list)
    _context_events: list[str] = field(default_factory=list)
    _active: bool = True
    _start_event: str | None = None

    @property
    def run_id(self) -> str | None:
        """Return the identity of this observed task, when capture is enabled."""
        return self._evidence.run_id if self._evidence is not None else None

    @property
    def session_id(self) -> str | None:
        """Return the trusted application session reported at this entry."""
        return self._evidence.session_id if self._evidence is not None else None

    @property
    def context_events(self) -> tuple[str, ...]:
        """Return bounded queued context identities for a local run report."""
        return tuple(self._context_events)

    def memory_source_name(self, input_at: str) -> str | None:
        """Return an opaque native message name for an application-owned user turn.

        Set it when Mem0's optional name is otherwise unused. The adapter
        observes the name on native history reads and the Journal verifies
        that the exact text is present at the original task input pointer.
        """
        evidence = self._evidence
        if (
            not self._active
            or self._start_event is None
            or evidence is None
            or not evidence.source.capture_input
            or not bounded_text(input_at, 256)
            or not input_at.startswith("/")
        ):
            return None
        return task_input_name(
            evidence.source.source.id, self._start_event, input_at
        )

    def recall_event(self, result: object) -> str | None:
        """Return the queued recall identity for this result object alone."""
        receipts = [
            recall.event_id
            for recall in self._recalls
            if recall.result is result
        ]
        return receipts[0] if len(receipts) == 1 else None

    def record_result(self, result: object) -> None:
        """Supply an actual result for the context manager's terminal boundary."""
        if self._active:
            self._result = result

    def record_context(
        self,
        request: object,
        *,
        model: str | None = None,
        response: object = None,
    ) -> None:
        """Observe an unsupported client's actual request without guessed origins.

        Use this hook at an actual request/return boundary that has no model
        Adapter. The request and response must already be materialized.
        Pass the designation sent with this request as model. Omit it when
        unknown, even if the response supplies a provider-specific name.
        """
        self._record_context(model, request, response, [])

    def record_tool(
        self,
        name: str,
        *,
        arguments: dict[str, object],
        result: object,
        status: OperationStatus = "returned",
    ) -> None:
        """Report an observed call and its result at the actual tool boundary."""
        if self._active and self._evidence is not None:
            with suppress(Exception):
                if bounded_text(name, 128):
                    self._evidence.tool(name, arguments, result, status)
                else:
                    self._evidence.gap()

    def _remember(self, recall: RecallEvidence) -> None:
        """Keep original objects alive only within this bounded actual task."""
        if self._active and len(self._recalls) < _MAX_LOCAL_LINKS:
            self._recalls.append(recall)

    def _submitted_memories(
        self, hint: ContextHint, supplied_messages: object, submitted: object
    ) -> tuple[list[SubmittedMemory], bool]:
        """Freeze qualified origins only for an authorized client request."""
        if (
            self._active
            and self._evidence is not None
            and self._evidence.source.capture_request
        ):
            return hint.submitted(supplied_messages, submitted)
        return [], False

    def _record_context(
        self,
        model: object,
        request: object,
        response: object,
        memories: list[SubmittedMemory],
        *,
        complete: bool = False,
    ) -> None:
        """Record this invocation and its validated, materialized fragments."""
        if not self._active or self._evidence is None:
            return
        try:
            event = self._evidence.context(
                model, request, response, memories, complete=complete
            )
            if (
                event is not None
                and len(self._context_events) < _MAX_CONTEXT_IDS
            ):
                self._context_events.append(event)
        except Exception:
            self._gap()

    def _gap(self) -> None:
        """Report capture failures without changing the application's result."""
        if self._active and self._evidence is not None:
            with suppress(Exception):
                self._evidence.gap()

    def _finish(self, outcome: TaskOutcome) -> None:
        """Emit one actual termination and release all remembered objects."""
        if self._active and self._evidence is not None:
            with suppress(Exception):
                self._evidence.result(outcome, self._result)
        self._active = False
        self._recalls.clear()
        self._result = None


@dataclass(frozen=True, slots=True)
class _Fields:
    """Configured materialized fields or decorator extraction functions."""

    input: object = None
    session_id: object = None
    principal: object = None
    business_time: object = None
    output: Callable[[object], object] | None = None


@dataclass(frozen=True, slots=True)
class _Entry:
    """One context-local entry and its task token, if it owns the task."""

    boundary: _Boundary
    scope: TaskScope
    token: Token[TaskScope | None] | None


_ENTRIES: ContextVar[tuple[_Entry, ...]] = ContextVar(
    "memscope_task_entries", default=()
)


class TaskEntry:
    """A decorator or an explicit context manager for an existing task."""

    def __init__(
        self,
        current: ContextVar[TaskScope | None],
        evidence: Callable[[str | None], TaskEvidence | None],
    ) -> None:
        """Bind the Task Scope to this SDK's existing execution worker."""
        self._current = current
        self._evidence = evidence

    @staticmethod
    async def outcome(
        operation: Awaitable[dict[str, object]],
    ) -> dict[str, object]:
        """Materialize a normal or held reply for a structured task transport.

        Call outside the Task Scope so its terminal evidence has been emitted.
        Other application errors propagate to the transport as usual.
        """
        try:
            return await operation
        except MemoryUsePaused as paused:
            return {"held": paused.result}

    @overload
    def __call__[**P, R](self, function: Callable[P, R]) -> Callable[P, R]: ...

    @overload
    def __call__(
        self,
        *,
        input: object = None,
        session_id: object = None,
        principal: object = None,
        business_time: object = None,
        output: Callable[[object], object] | None = None,
    ) -> _Boundary: ...

    def __call__(
        self,
        function: Callable[..., object] | None = None,
        *,
        input: object = None,
        session_id: object = None,
        principal: object = None,
        business_time: object = None,
        output: Callable[[object], object] | None = None,
    ) -> _Boundary | Callable[..., object]:
        """Observe a real task, with optional approved field extraction."""
        boundary = _Boundary(
            self._current,
            self._evidence,
            _Fields(input, session_id, principal, business_time, output),
        )
        return boundary(function) if function is not None else boundary


class _Boundary:
    """Reuse the same lifecycle in a decorator or an explicit scope."""

    def __init__(
        self,
        current: ContextVar[TaskScope | None],
        evidence: Callable[[str | None], TaskEvidence | None],
        fields: _Fields,
    ) -> None:
        self._current = current
        self._evidence = evidence
        self._fields = fields

    def __call__[**P, R](self, function: Callable[P, R]) -> Callable[P, R]:
        """Preserve the original call, return object, and exception contract."""
        if inspect.isgeneratorfunction(function) or inspect.isasyncgenfunction(
            function
        ):

            @wraps(function)
            def lazy(*args: P.args, **kwargs: P.kwargs) -> R:
                self._mark_gap()
                return cast("R", function(*args, **kwargs))

            return lazy

        if inspect.iscoroutinefunction(function):

            @wraps(function)
            async def asynchronous(*args: P.args, **kwargs: P.kwargs) -> object:
                boundary = self._for_call(args, kwargs)
                with boundary as scope:
                    result = await cast(
                        "Awaitable[object]", function(*args, **kwargs)
                    )
                    if boundary._owns_task():
                        boundary._record_return(scope, result)
                    return result

            return cast("Callable[P, R]", asynchronous)

        @wraps(function)
        def synchronous(*args: P.args, **kwargs: P.kwargs) -> R:
            boundary = self._for_call(args, kwargs)
            with boundary as scope:
                result = function(*args, **kwargs)
                if boundary._owns_task():
                    boundary._record_return(scope, result)
                return result

        return synchronous

    def _for_call(
        self, args: tuple[object, ...], kwargs: dict[str, object]
    ) -> _Boundary:
        """Materialize explicitly mapped fields once per actual outer call."""
        inherited = self._current.get()
        if inherited is not None and inherited._active:
            return _Boundary(self._current, self._evidence, _Fields())
        available = self._evidence(None)
        if available is None:
            return _Boundary(self._current, lambda _: None, _Fields())
        missing = False

        def read(value: object) -> object:
            nonlocal missing
            if callable(value):
                try:
                    return value(*args, **kwargs)
                except Exception:
                    missing = True
            return value if not callable(value) else None

        resolved = _Fields(
            read(self._fields.input)
            if available.source.capture_input
            else None,
            read(self._fields.session_id),
            read(self._fields.principal),
            read(self._fields.business_time),
            self._fields.output,
        )
        if missing:
            with suppress(Exception):
                available.collector.record_gap()

        # Keep the same negotiated policy across selector evaluation and entry.
        def evidence(session: str | None) -> TaskEvidence:
            return replace(available, session_id=session)

        return _Boundary(self._current, evidence, resolved)

    def _record_return(self, scope: TaskScope, result: object) -> None:
        """Use an approved result selector or the materialized native string."""
        policy = scope._evidence
        if policy is None:
            return
        lazy = (
            type(result) is GeneratorType
            or type(result) is AsyncGeneratorType
            or _has_await_slot(type(result))
        )
        if lazy:
            # Returning a lazy object does not observe its terminal boundary.
            scope._gap()
            scope._active = False
            return
        if not policy.source.capture_output:
            return
        try:
            if self._fields.output is not None:
                scope.record_result(self._fields.output(result))
            elif type(result) is str:
                scope.record_result(result)
        except Exception:
            scope._gap()

    def _mark_gap(self) -> None:
        """Report an unsupported entry independent of any invented context."""
        evidence = self._evidence(None)
        if evidence is not None:
            with suppress(Exception):
                evidence.collector.record_gap()

    def _owns_task(self) -> bool:
        """Distinguish returning from a nested call from ending a task."""
        entries = _ENTRIES.get()
        return (
            bool(entries)
            and entries[-1].boundary is self
            and entries[-1].token is not None
        )

    def __enter__(self) -> TaskScope:
        """Open one real capture root while inheriting any existing task."""
        entries = _ENTRIES.get()
        inherited = self._current.get()
        if inherited is not None and inherited._active:
            _ENTRIES.set((*entries, _Entry(self, inherited, None)))
            return inherited
        session = self._fields.session_id
        scope = TaskScope(
            self._evidence(session if bounded_text(session, 128) else None)
        )
        token = self._current.set(scope)
        _ENTRIES.set((*entries, _Entry(self, scope, token)))
        evidence = scope._evidence
        if evidence is not None:
            try:
                scope._start_event = evidence.start(
                    self._fields.input,
                    self._fields.principal
                    if type(self._fields.principal) is TaskAuthentication
                    else None,
                    self._fields.business_time
                    if type(self._fields.business_time) is BusinessTime
                    else None,
                )
            except Exception:
                scope._gap()
        return scope

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Capture the observed terminal disposition and preserve exceptions."""
        entries = _ENTRIES.get()
        if not entries or entries[-1].boundary is not self:
            return
        entry = entries[-1]
        _ENTRIES.set(entries[:-1])
        if entry.token is None:
            return
        try:
            outcome: TaskOutcome
            if exc_type is None:
                outcome = "completed"
            elif isinstance(exc, MemoryUsePaused):
                entry.scope.record_result({"status": exc.result["status"]})
                outcome = "completed"
            elif isinstance(exc, (asyncio.CancelledError, KeyboardInterrupt)):
                outcome = "cancelled"
            else:
                outcome = "failed"
            entry.scope._finish(outcome)
        finally:
            self._current.reset(entry.token)


def _has_await_slot(cls: type[object]) -> bool:
    """Inspect native class dictionaries without calling a proxy or metaclass.

    ABC checks and inspect.getattr_static may run custom class attribute
    handlers. The built-in descriptors bypass those handlers and leave the
    object and its await protocol untouched.
    """
    hierarchy: tuple[type[object], ...] = type.__dict__["__mro__"].__get__(cls)
    namespace = type.__dict__["__dict__"]
    return any("__await__" in namespace.__get__(base) for base in hierarchy)

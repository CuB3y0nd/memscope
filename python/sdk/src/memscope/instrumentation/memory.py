"""Observe Mem0/Qdrant commits and returned recall without extra native calls."""

import uuid
from collections.abc import Callable
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from typing import cast

from memscope.capture.collector import Collector
from memscope.capture.evidence.fields import bounded_text, native_timestamp
from memscope.capture.evidence.types import (
    OperationStatus,
    RecallHit,
    RecallSlot,
    capture_text,
)
from memscope.instrumentation.extraction import extraction_inputs
from memscope.instrumentation.instances import (
    Placement,
    attach,
    concrete,
    installed,
    native_memory_call,
    placement,
)
from memscope.instrumentation.scope import TaskScope

RELEASE = "2.2.1"
_QDRANT_RELEASE = "1.20.0"
_MAX_WRITES = 256


@dataclass(frozen=True, slots=True)
class _Call:
    """Actual native memory operation's context, when available."""

    operation_id: str
    session_id: str | None
    scope: TaskScope | None

    @property
    def run_id(self) -> str | None:
        """Return the propagated task only when this operation belongs to it."""
        return self.scope.run_id if self.scope is not None else None


@dataclass(frozen=True, slots=True)
class _Commit:
    """Completed Qdrant write and actual materialized native revision evidence."""

    event_id: str
    text: str
    created_at: str
    updated_at: str

    def matches(self, text: str, item: dict[str, object]) -> bool:
        """Check both native timestamps and the exact text at the returned slot."""
        return (
            native_timestamp(item.get("created_at")) == self.created_at
            and native_timestamp(item.get("updated_at")) == self.updated_at
            and self.text == text
        )


def supports(value: object) -> bool:
    """Match the exact supported Mem0 memory client, with no speculative adapter."""
    return concrete(value, "mem0.memory.main", "Memory")


def instrument(
    store: object,
    marker: Placement,
    collector: Collector,
    current: ContextVar[TaskScope | None],
) -> bool:
    """Observe a qualified isolated client's provider receipt and recall boundaries."""
    if not installed("mem0ai", RELEASE) or not installed(
        "qdrant-client", _QDRANT_RELEASE
    ):
        return False
    vector = getattr(store, "vector_store", None)
    if not concrete(vector, "mem0.vector_stores.qdrant", "Qdrant"):
        return False
    qdrant = getattr(vector, "client", None)
    collection = getattr(vector, "collection_name", None)
    if (
        not concrete(qdrant, "qdrant_client.qdrant_client", "QdrantClient")
        or placement(qdrant) is not None
        or not bounded_text(collection, 256)
    ):
        return False

    calls: ContextVar[_Call | None] = ContextVar(
        "memscope_memory_operation", default=None
    )
    writes: dict[str, _Commit] = {}
    methods = {
        name: _mutation_call(getattr(store, name), calls, current, collector)
        for name in ("add", "update", "delete")
    }
    search = cast("Callable[..., object]", getattr(store, "search", None))

    @wraps(search)
    def observed_search(*args: object, **kwargs: object) -> object:
        """Observe the actual returned order and leave the result object intact."""
        scope = _task(current)
        native_token = native_memory_call.set(
            lambda: _gap(collector, _Call("", None, scope))
        )
        try:
            result = search(*args, **kwargs)
        finally:
            native_memory_call.reset(native_token)
        try:
            query = _arg(args, kwargs, 0, "query")
            if bounded_text(query, 4096):
                _observe_recall(
                    collector, marker.source, query, result, writes, scope
                )
            else:
                _gap(collector, _Call("", None, scope))
        except Exception:
            _gap(collector, _Call("", None, scope))
        return result

    if not _instrument_storage(
        qdrant, marker, collection, collector, calls, writes
    ):
        return False
    llm = getattr(store, "llm", None)
    client = getattr(llm, "client", None)
    if (
        concrete(client, "ollama._client", "Client")
        and installed("ollama", "0.6.5")
        and placement(client) is None
    ):
        _instrument_extraction(client, marker, collector, calls)
    attach(store, marker, {**methods, "search": observed_search})
    return True


def _task(current: ContextVar[TaskScope | None]) -> TaskScope | None:
    """Exclude prior tasks even if detached application work kept their context."""
    scope = current.get()
    return scope if scope is not None and scope._active else None


def _arg(
    args: tuple[object, ...],
    kwargs: dict[str, object],
    position: int,
    name: str,
) -> object:
    """Inspect an original argument without supplying or reconstructing it."""
    return args[position] if len(args) > position else kwargs.get(name)


def _mutation_call(
    native: Callable[..., object],
    calls: ContextVar[_Call | None],
    current: ContextVar[TaskScope | None],
    collector: Collector,
) -> Callable[..., object]:
    """Provide actual call scope while forwarding the original invocation once."""

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        scope = _task(current)
        native_session = kwargs.get("run_id")
        session = (
            scope.session_id
            if scope is not None
            else native_session
            if bounded_text(native_session, 128)
            else None
        )
        call = _Call(str(uuid.uuid4()), session, scope)
        token = calls.set(call)
        marker = native_memory_call.set(lambda: _gap(collector, call))
        try:
            return native(*args, **kwargs)
        finally:
            native_memory_call.reset(marker)
            calls.reset(token)

    return observe


def _gap(collector: Collector, call: _Call | None) -> None:
    """Record an unavailable observation while preserving native behavior."""
    with suppress(Exception):
        collector.record_gap(
            session_id=call.session_id if call is not None else None,
            run_id=call.run_id if call is not None else None,
        )


def _instrument_storage(
    client: object,
    marker: Placement,
    collection: str,
    collector: Collector,
    calls: ContextVar[_Call | None],
    writes: dict[str, _Commit],
) -> bool:
    """Read only completed receipt-backed changes on this collection."""
    from qdrant_client.models import PointIdsList, PointStruct, UpdateResult

    def wrap(name: str) -> Callable[..., object]:
        native = cast("Callable[..., object]", getattr(client, name))

        @wraps(native)
        def observe(*args: object, **kwargs: object) -> object:
            call = calls.get()
            nest = _arg(args, kwargs, 0, "collection_name")
            in_scope = (
                call is not None and type(nest) is str and nest == collection
            )
            try:
                result = native(*args, **kwargs)
            except BaseException:
                if in_scope:
                    writes.clear()
                    _gap(collector, call)
                raise
            if call is None or not in_scope:
                return result
            try:
                wait_index = 4 if name == "set_payload" else 2
                wait = (
                    args[wait_index]
                    if len(args) > wait_index
                    else kwargs.get("wait", True)
                )
                if (
                    wait is not True
                    or type(result) is not UpdateResult
                    or result.status.value != "completed"
                ):
                    writes.clear()
                    _gap(collector, call)
                elif name == "delete":
                    selection = _arg(args, kwargs, 1, "points_selector")
                    deletions = (
                        selection.points
                        if type(selection) is PointIdsList
                        else None
                    )
                    if (
                        type(deletions) is not list
                        or not 0 < len(deletions) <= _MAX_WRITES
                    ):
                        writes.clear()
                        _gap(collector, call)
                    else:
                        for point in deletions:
                            native_id = _native_id(point)
                            if native_id is not None:
                                writes.pop(native_id, None)
                                collector.record_deletion(
                                    native_id,
                                    session_id=call.session_id,
                                    run_id=call.run_id,
                                )
                            else:
                                _gap(collector, call)
                elif name == "upsert":
                    upserts = _arg(args, kwargs, 1, "points")
                    if (
                        type(upserts) is not list and type(upserts) is not tuple
                    ) or not 0 < len(upserts) <= _MAX_WRITES:
                        writes.clear()
                        _gap(collector, call)
                    else:
                        for point in upserts:
                            if type(point) is not PointStruct:
                                writes.clear()
                                _gap(collector, call)
                                break
                            _commit(
                                collector, call, writes, point.id, point.payload
                            )
                else:
                    payload = _arg(args, kwargs, 1, "payload")
                    updates = _arg(args, kwargs, 2, "points")
                    if (
                        type(updates) is list
                        and 0 < len(updates) <= _MAX_WRITES
                    ):
                        for point in updates:
                            _commit(collector, call, writes, point, payload)
                    else:
                        writes.clear()
                        _gap(collector, call)
            except Exception:
                writes.clear()
                _gap(collector, call)
            return result

        return observe

    attach(
        client,
        marker,
        {name: wrap(name) for name in ("upsert", "delete", "set_payload")},
    )
    return True


def _native_id(value: object) -> str | None:
    """Accept only the adapter's native point identity representation."""
    if type(value) is int and 0 <= value < 1 << 64:
        return str(value)
    if type(value) is uuid.UUID:
        return str(value)
    return value if bounded_text(value, 128) else None


def _commit(
    collector: Collector,
    call: _Call,
    writes: dict[str, _Commit],
    point: object,
    payload: object,
) -> None:
    """Observe one candidate only from the materialized committed write payload."""
    native_id = _native_id(point)
    if native_id is None or type(payload) is not dict:
        writes.clear()
        _gap(collector, call)
        return
    writes.pop(native_id, None)
    text = payload.get("data")
    if not bounded_text(text, 8192):
        _gap(collector, call)
        return
    created_at = native_timestamp(payload.get("created_at"))
    updated_at = native_timestamp(payload.get("updated_at"))
    captured = collector.record_write(
        native_id,
        text,
        session_id=call.session_id,
        run_id=call.run_id,
        created_at=created_at,
        updated_at=updated_at,
        operation_id=call.operation_id if call.session_id is not None else None,
    )
    if (
        captured is not None
        and created_at is not None
        and updated_at is not None
    ):
        if len(writes) >= _MAX_WRITES:
            writes.pop(next(iter(writes)), None)
        writes[native_id] = _Commit(captured, text, created_at, updated_at)


def _observe_recall(
    collector: Collector,
    source: str,
    query: str,
    result: object,
    writes: dict[str, _Commit],
    scope: TaskScope | None,
) -> None:
    """Keep exact original positions and only associate version proof when present."""
    hits = result.get("results") if type(result) is dict else None
    if type(hits) is not list or len(hits) > 20:
        _gap(collector, _Call("", None, scope))
        return
    captured: list[RecallHit] = []
    for item in hits:
        if type(item) is not dict:
            _gap(collector, _Call("", None, scope))
            return
        native_id = _native_id(item.get("id"))
        text = item.get("memory")
        if native_id is None or not bounded_text(text, 8192):
            _gap(collector, _Call("", None, scope))
            return
        write = writes.get(native_id)
        captured.append(
            {
                "native_id": native_id,
                "text": text,
                "mutation_event_id": (
                    write.event_id
                    if write is not None and write.matches(text, item)
                    else None
                ),
            }
        )
    event = collector.record_recall(
        query,
        captured,
        session_id=scope.session_id if scope is not None else None,
        run_id=scope.run_id if scope is not None else None,
    )
    if event is not None and scope is not None:
        slots: tuple[RecallSlot, ...] = tuple(
            {
                "source_id": source,
                "event_id": event,
                "position": index,
                "native_id": hit["native_id"],
            }
            for index, hit in enumerate(captured)
        )
        scope._remember(result, event, slots)


def _instrument_extraction(
    client: object,
    marker: Placement,
    collector: Collector,
    calls: ContextVar[_Call | None],
) -> None:
    """Observe the pinned Mem0 extraction client's already materialized messages."""
    native = cast("Callable[..., object]", getattr(client, "chat", None))

    def capture(
        call: _Call,
        status: OperationStatus,
        messages: object,
        response: object = None,
    ) -> None:
        with suppress(Exception):
            if call.session_id is None:
                _gap(collector, call)
                return
            response_message = (
                vars(response).get("message")
                if concrete(response, "ollama._types", "ChatResponse")
                else None
            )
            text = (
                vars(response_message).get("content")
                if concrete(response_message, "ollama._types", "Message")
                else None
            )
            collector.record_extraction(
                operation_id=call.operation_id,
                session_id=call.session_id,
                run_id=call.run_id,
                status=status,
                inputs=extraction_inputs(messages),
                output=capture_text(
                    text if type(text) is str else None,
                    truncated=response_message is not None
                    and vars(response).get("done_reason") == "length",
                ),
            )

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        call = calls.get()
        try:
            response = native(*args, **kwargs)
        except KeyboardInterrupt:
            if call is not None:
                capture(call, "cancelled", _arg(args, kwargs, 1, "messages"))
            raise
        except Exception:
            if call is not None:
                capture(call, "failed", _arg(args, kwargs, 1, "messages"))
            raise
        if call is not None:
            capture(
                call, "returned", _arg(args, kwargs, 1, "messages"), response
            )
        return response

    attach(client, marker, {"chat": observe})

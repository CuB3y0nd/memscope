"""Interpret materialized Qdrant receipts from the observed Mem0 collection."""

import uuid
from collections import OrderedDict
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from threading import Lock
from typing import cast

from memscope.capture.collector import Collector
from memscope.capture.evidence.fields import (
    MAX_MEMORY_TEXT_BYTES,
    MAX_NATIVE_ID_BYTES,
    bounded_text,
    native_timestamp,
)
from memscope.instrumentation.instances import Placement, argument, attach
from memscope.instrumentation.mem0.operation import MemoryCall

# Bound the work done on the application's thread per completed native call.
_MAX_RECEIPT_POINTS = 256
# Retain only recent proof for linking recalls to already enqueued writes.
_MAX_RECALL_LINKS = 256


@dataclass(frozen=True, slots=True)
class _Revision:
    """Exact text and native timestamps attached to an observed write."""

    event_id: str
    text: str
    created_at: str
    updated_at: str


class RevisionLinks:
    """Keep bounded per-instance proof for recall-to-write links.

    Eviction only limits which historical write can be proved from the recall.
    The queued write and the recall payload remain independent evidence.
    """

    def __init__(self) -> None:
        """Start without any proof for records that predate instrumentation."""
        self._revisions: OrderedDict[str, _Revision] = OrderedDict()
        self._lock = Lock()

    def remember(
        self,
        native_id: str,
        event_id: str,
        text: str,
        created_at: str,
        updated_at: str,
    ) -> None:
        """Keep an observed revision after the collector accepted its evidence."""
        revision = _Revision(event_id, text, created_at, updated_at)
        with self._lock:
            self._revisions[native_id] = revision
            self._revisions.move_to_end(native_id)
            if len(self._revisions) > _MAX_RECALL_LINKS:
                self._revisions.popitem(last=False)

    def forget(self, native_id: str) -> None:
        """Stop linking a native record when its observed value changes."""
        with self._lock:
            self._revisions.pop(native_id, None)

    def clear(self) -> None:
        """Discard link proof when an in-scope receipt cannot be interpreted."""
        with self._lock:
            self._revisions.clear()

    def match(
        self, native_id: str, text: str, item: dict[str, object]
    ) -> str | None:
        """Return a write reference when both native timestamps and text agree."""
        with self._lock:
            revision = self._revisions.get(native_id)
        if (
            revision is not None
            and revision.text == text
            and revision.created_at == native_timestamp(item.get("created_at"))
            and revision.updated_at == native_timestamp(item.get("updated_at"))
        ):
            return revision.event_id
        return None


def point_identity(value: object) -> str | None:
    """Map supported Qdrant point IDs without invoking user-defined conversion."""
    if type(value) is int and 0 <= value < 1 << 64:
        return str(value)
    if type(value) is uuid.UUID:
        return str(value)
    return value if bounded_text(value, MAX_NATIVE_ID_BYTES) else None


def observe_receipts(
    client: object,
    marker: Placement,
    collection: str,
    collector: Collector,
    calls: ContextVar[MemoryCall | None],
    revisions: RevisionLinks,
) -> None:
    """Observe completed writes without issuing any reads or retrying writes.

    The caller has verified this client's version, unique placement, and actual
    collection. Only matching calls within a native Mem0 operation can emit
    evidence. Unrecognized in-scope receipts invalidate cached link proof and
    produce a capture gap.
    """
    from qdrant_client.models import PointIdsList, PointStruct, UpdateResult

    def gap(call: MemoryCall) -> None:
        revisions.clear()
        call.record_gap(collector)

    def write(call: MemoryCall, point: object, payload: object) -> None:
        native_id = point_identity(point)
        if native_id is None or type(payload) is not dict:
            gap(call)
            return
        revisions.forget(native_id)
        text = payload.get("data")
        if not bounded_text(text, MAX_MEMORY_TEXT_BYTES):
            call.record_gap(collector)
            return
        created_at = native_timestamp(payload.get("created_at"))
        updated_at = native_timestamp(payload.get("updated_at"))
        event_id = collector.record_write(
            native_id,
            text,
            session_id=call.session_id,
            run_id=call.run_id,
            created_at=created_at,
            updated_at=updated_at,
            operation_id=call.operation_id
            if call.session_id is not None
            else None,
        )
        if (
            event_id is not None
            and created_at is not None
            and updated_at is not None
        ):
            revisions.remember(
                native_id, event_id, text, created_at, updated_at
            )

    def delete(call: MemoryCall, selection: object) -> None:
        points = selection.points if type(selection) is PointIdsList else None
        if (
            type(points) is not list
            or not 0 < len(points) <= _MAX_RECEIPT_POINTS
        ):
            gap(call)
            return
        for point in points:
            native_id = point_identity(point)
            if native_id is None:
                call.record_gap(collector)
                continue
            revisions.forget(native_id)
            collector.record_deletion(
                native_id,
                session_id=call.session_id,
                run_id=call.run_id,
            )

    def upsert(call: MemoryCall, points: object) -> None:
        if (
            type(points) is not list and type(points) is not tuple
        ) or not 0 < len(points) <= _MAX_RECEIPT_POINTS:
            gap(call)
            return
        for point in points:
            if type(point) is not PointStruct:
                gap(call)
                return
            write(call, point.id, point.payload)

    def set_payload(call: MemoryCall, points: object, payload: object) -> None:
        if (
            type(points) is not list
            or not 0 < len(points) <= _MAX_RECEIPT_POINTS
        ):
            gap(call)
            return
        for point in points:
            write(call, point, payload)

    def wrap(name: str, wait_position: int) -> Callable[..., object]:
        native = cast("Callable[..., object]", getattr(client, name))

        @wraps(native)
        def observe(*args: object, **kwargs: object) -> object:
            call = calls.get()
            actual_collection = argument(args, kwargs, 0, "collection_name")
            in_scope = (
                type(actual_collection) is str
                and actual_collection == collection
            )
            try:
                result = native(*args, **kwargs)
            except BaseException:
                if call is not None and in_scope:
                    gap(call)
                raise
            if call is None or not in_scope:
                return result
            try:
                wait = (
                    args[wait_position]
                    if len(args) > wait_position
                    else kwargs.get("wait", True)
                )
                if (
                    wait is not True
                    or type(result) is not UpdateResult
                    or result.status.value != "completed"
                ):
                    gap(call)
                elif name == "delete":
                    delete(call, argument(args, kwargs, 1, "points_selector"))
                elif name == "upsert":
                    upsert(call, argument(args, kwargs, 1, "points"))
                else:
                    set_payload(
                        call,
                        argument(args, kwargs, 2, "points"),
                        argument(args, kwargs, 1, "payload"),
                    )
            except Exception:
                gap(call)
            return result

        return observe

    attach(
        client,
        marker,
        {
            "upsert": wrap("upsert", 2),
            "delete": wrap("delete", 2),
            "set_payload": wrap("set_payload", 4),
        },
    )

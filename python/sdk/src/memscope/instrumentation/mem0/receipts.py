"""Interpret materialized Qdrant receipts from the observed Mem0 collection."""

import uuid
from collections.abc import Callable
from contextvars import ContextVar
from functools import wraps
from typing import cast

from memscope.capture.evidence.fields import (
    MAX_MEMORY_TEXT_BYTES,
    MAX_NATIVE_ID_BYTES,
    bounded_text,
)
from memscope.capture.evidence.types import NativeWrite
from memscope.capture.memory import record_deletion, record_write
from memscope.instrumentation.instances import Placement, argument, attach
from memscope.instrumentation.mem0.operation import MemoryCall

# Bound the work done on the application's thread per completed native call.
_MAX_RECEIPT_POINTS = 256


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
    calls: ContextVar[MemoryCall | None],
    *,
    remote: bool,
) -> None:
    """Observe completed writes without issuing any reads or retrying writes.

    The caller has verified this client's version, unique placement, and actual
    collection. Only matching calls within a native Mem0 operation can emit
    evidence. Unrecognized in-scope receipts produce a capture gap.
    """
    from qdrant_client.models import PointIdsList, PointStruct, UpdateResult

    def write(
        call: MemoryCall,
        point: object,
        payload: object,
        *,
        from_insert: bool = False,
        receipt: NativeWrite | None = None,
    ) -> None:
        native_id = point_identity(point)
        if native_id is None or type(payload) is not dict:
            call.record_gap()
            return
        text = payload.get("data")
        if not bounded_text(text, MAX_MEMORY_TEXT_BYTES):
            call.record_gap()
            return
        extracted = call.extracted_writes
        extraction_event_id = (
            extracted.event_id
            if from_insert
            and extracted is not None
            and extracted.requests == 1
            and extracted.inserting
            else None
        )
        record_write(
            call.collector,
            native_id,
            text,
            session_id=call.session_id,
            run_id=call.run_id,
            created_at=payload.get("created_at"),
            updated_at=payload.get("updated_at"),
            operation_id=call.operation_id,
            native_write=receipt,
            extraction_event_id=extraction_event_id,
        )

    def delete(call: MemoryCall, selection: object) -> None:
        points = selection.points if type(selection) is PointIdsList else None
        if (
            type(points) is not list
            or not 0 < len(points) <= _MAX_RECEIPT_POINTS
        ):
            call.record_gap()
            return
        for point in points:
            native_id = point_identity(point)
            if native_id is None:
                call.record_gap()
                continue
            record_deletion(
                call.collector,
                native_id,
                operation_id=call.operation_id,
                session_id=call.session_id,
                run_id=call.run_id,
            )

    def upsert(call: MemoryCall, points: object, position: object) -> None:
        """Attach one completed position to each unambiguous point in the batch."""
        if (
            type(points) is not list and type(points) is not tuple
        ) or not 0 < len(points) <= _MAX_RECEIPT_POINTS:
            call.record_gap()
            return
        receipt = None
        scope = call.revision_scope if remote else None
        if scope is not None and scope.native_scope == collection:
            revision = scope.revision(position)
            # A batch may reuse one position across distinct points, but a
            # repeated ID has no unique payload at that position.
            identities = {
                point_identity(point.id)
                for point in points
                if type(point) is PointStruct
            }
            if (
                revision is not None
                and None not in identities
                and len(identities) == len(points)
            ):
                receipt = NativeWrite(
                    native_scope=revision["native_scope"],
                    scope_lifecycle=revision["scope_lifecycle"],
                    position=revision["position"],
                )
        for point in points:
            if type(point) is not PointStruct:
                call.record_gap()
                return
            write(
                call, point.id, point.payload, from_insert=True, receipt=receipt
            )

    def set_payload(call: MemoryCall, points: object, payload: object) -> None:
        if (
            type(points) is not list
            or not 0 < len(points) <= _MAX_RECEIPT_POINTS
        ):
            call.record_gap()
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
                    call.record_gap()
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
                    call.record_gap()
                elif name == "delete":
                    delete(call, argument(args, kwargs, 1, "points_selector"))
                elif name == "upsert":
                    upsert(
                        call,
                        argument(args, kwargs, 1, "points"),
                        result.operation_id,
                    )
                else:
                    set_payload(
                        call,
                        argument(args, kwargs, 2, "points"),
                        argument(args, kwargs, 1, "payload"),
                    )
            except Exception:
                call.record_gap()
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

"""Observe confirmed Qdrant point writes made by the pinned Mem0 integration."""

from collections.abc import Iterator
from contextlib import contextmanager, suppress

from memscope import Collector
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, UpdateResult


@contextmanager
def observe_writes(
    client: QdrantClient,
    collection: str,
    collector: Collector,
    writes: dict[str, tuple[str, str]],
    session_id: str,
    *,
    operation_id: str | None = None,
) -> Iterator[None]:
    """Capture completed upserts on the reference Target's dedicated client.

    Args:
        client: Qdrant client owned by this replay.
        collection: Collection whose completed upserts may be captured.
        collector: Backend Adapter's asynchronous queue.
        writes: Mutable map from native IDs to the latest captured event and text.
        session_id: Original operation's session identity.
        operation_id: Associated extraction UUID if one was observed.

    Yields:
        Control with the upsert hook installed. It forwards the original call
        once, preserves its return and errors, and restores the method on exit.
        An unconfirmed write invalidates affected recall links and records a
        gap. If the point identities are unavailable, discard all links for
        this collection.
    """
    native = client.upsert

    def report_unconfirmed(points: object) -> None:
        """Discard older links to points that may have been overwritten."""
        if type(points) is list or type(points) is tuple:
            for point in points:
                if not isinstance(point, PointStruct):
                    writes.clear()
                    break
                writes.pop(str(point.id), None)
        else:
            writes.clear()
        # Gap reporting must preserve the result or exception from the native call.
        with suppress(Exception):
            collector.record_gap(session_id=session_id)

    def observe(*args: object, **kwargs: object) -> UpdateResult:
        """Capture confirmed writes and keep ambiguous outcomes visible."""
        name = args[0] if args else kwargs.get("collection_name")
        in_scope = type(name) is str and name == collection
        points = args[1] if len(args) > 1 else kwargs.get("points")
        try:
            receipt = native(*args, **kwargs)  # type: ignore[arg-type]  # Forward native arguments without reconstruction.
        except BaseException:
            if in_scope:
                report_unconfirmed(points)
            raise
        if not in_scope:
            return receipt

        try:
            wait = args[2] if len(args) > 2 else kwargs.get("wait", True)
            if wait is not True or receipt.status.value != "completed":
                report_unconfirmed(points)
                return receipt
            if type(points) is not list and type(points) is not tuple:
                report_unconfirmed(points)
                return receipt
            for point in points:
                if not isinstance(point, PointStruct):
                    report_unconfirmed(None)
                    break
                native_id = str(point.id)
                writes.pop(native_id, None)
                payload = point.payload or {}
                body = payload.get("data")
                if type(body) is not str:
                    collector.record_gap(session_id=session_id)
                    continue
                event_id = collector.record_write(
                    native_id,
                    body,
                    session_id=session_id,
                    created_at=payload.get("created_at"),
                    updated_at=payload.get("updated_at"),
                    operation_id=operation_id,
                )
                if event_id is not None:
                    writes[native_id] = (event_id, body)
        except Exception:
            report_unconfirmed(None)
        return receipt

    # Only the reference Target's dedicated client is wrapped for this call scope.
    client.upsert = observe  # type: ignore[method-assign]
    try:
        yield
    finally:
        client.upsert = native  # type: ignore[method-assign]

"""Observe confirmed Qdrant point writes made by the pinned Mem0 integration."""

from collections.abc import Iterator
from contextlib import contextmanager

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
        Ambiguous point data invalidates affected links and records a gap.
    """
    native = client.upsert

    def observe(*args: object, **kwargs: object) -> UpdateResult:
        """Capture only acknowledged writes from a materialized batch."""
        receipt = native(*args, **kwargs)  # type: ignore[arg-type]  # Forward native arguments without reconstruction.
        try:
            name = args[0] if args else kwargs.get("collection_name")
            wait = args[2] if len(args) > 2 else kwargs.get("wait", True)
            if (
                name == collection
                and wait is True
                and receipt.status.value == "completed"
            ):
                points = args[1] if len(args) > 1 else kwargs.get("points")
                if type(points) is not list and type(points) is not tuple:
                    writes.clear()
                    collector.record_gap()
                    return receipt
                for point in points:
                    if not isinstance(point, PointStruct):
                        writes.clear()
                        collector.record_gap()
                        break
                    native_id = str(point.id)
                    writes.pop(native_id, None)
                    payload = point.payload or {}
                    body = payload.get("data")
                    if type(body) is not str:
                        collector.record_gap()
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
            writes.clear()
            collector.record_gap()
        return receipt

    # Only the reference Target's dedicated client is wrapped for this call scope.
    client.upsert = observe  # type: ignore[method-assign]
    try:
        yield
    finally:
        client.upsert = native  # type: ignore[method-assign]

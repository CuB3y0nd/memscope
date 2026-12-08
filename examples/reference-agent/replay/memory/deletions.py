"""Observe confirmed single-record deletes in the pinned Mem0 adapter."""

from collections.abc import Iterator
from contextlib import contextmanager

from memscope import Collector
from qdrant_client import QdrantClient
from qdrant_client.models import PointIdsList, UpdateResult


@contextmanager
def observe_deletion(
    client: QdrantClient,
    collection: str,
    collector: Collector,
    native_id: str,
    *,
    session_id: str | None = None,
) -> Iterator[None]:
    """Observe a confirmed single-record removal during the native delete.

    Args:
        client: Qdrant client owned by the reference Target.
        collection: Collection in which the delete is expected.
        collector: Queue for the Backend Adapter's observations.
        native_id: Exact record selected by the native delete.
        session_id: Session associated with the delete when available.

    Yields:
        Control with the original delete method wrapped until scope exit.
        Capture relies on a completed receipt for the exact point selector.
        It records the vector removal even if a later Mem0 history step fails.
    """
    native = client.delete

    def observe(*args: object, **kwargs: object) -> UpdateResult:
        receipt = native(*args, **kwargs)  # type: ignore[arg-type]
        try:
            name = args[0] if args else kwargs.get("collection_name")
            selector = (
                args[1] if len(args) > 1 else kwargs.get("points_selector")
            )
            wait = args[2] if len(args) > 2 else kwargs.get("wait", True)
            if (
                name == collection
                and isinstance(selector, PointIdsList)
                and selector.points == [native_id]
            ):
                if wait is True and receipt.status.value == "completed":
                    collector.record_deletion(native_id, session_id=session_id)
                else:
                    collector.record_gap(session_id=session_id)
        except Exception:
            collector.record_gap(session_id=session_id)
        return receipt

    client.delete = observe  # type: ignore[method-assign]
    try:
        yield
    finally:
        client.delete = native  # type: ignore[method-assign]

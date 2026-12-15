"""Name and dispose of the pinned Mem0 Qdrant collections."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from qdrant_client import QdrantClient


def entity_collection_name(collection: str) -> str:
    """Return the auxiliary name Mem0 2.2.1 derives for Qdrant."""
    return f"{collection}_entities"


@contextmanager
def remove_native_resource(
    remove: Callable[[], bool | None], description: str
) -> Iterator[None]:
    """Release one resource and preserve the operation error on cleanup failure."""
    failure: BaseException | None = None
    try:
        yield
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            if remove() is not True:
                raise RuntimeError(f"Unconfirmed removal of {description}")
        except Exception as cleanup:
            if failure is None:
                raise
            failure.add_note(f"Failed to remove {description}: {cleanup}")


@contextmanager
def disposable_collections(
    qdrant: QdrantClient, collection: str
) -> Iterator[None]:
    """Remove a private collection and its lazily created entity index on exit.

    The caller owns the unique names on the given Qdrant instance. Attempt
    both removals after a partial creation or an exception in the caller.
    """
    entities = entity_collection_name(collection)
    with (
        remove_native_resource(
            lambda: (
                not qdrant.collection_exists(collection)
                or qdrant.delete_collection(collection)
            ),
            "disposable memory collection",
        ),
        remove_native_resource(
            lambda: (
                not qdrant.collection_exists(entities)
                or qdrant.delete_collection(entities)
            ),
            "disposable entity collection",
        ),
    ):
        yield

"""Read Qdrant ordering evidence in the isolated native controls."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal
from unittest.mock import patch

from benchmark_agent.profile import PROFILE
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Filter,
    HasIdCondition,
    UpdateResult,
    UpdateStatus,
)


@contextmanager
def observe_receipts(
    client: QdrantClient, method: Literal["upsert", "delete"]
) -> Iterator[list[UpdateResult]]:
    """Collect native receipts without changing the operation under test."""
    native: Callable[..., UpdateResult] = getattr(client, method)
    receipts: list[UpdateResult] = []

    def observe(*args: object, **kwargs: object) -> UpdateResult:
        receipt = native(*args, **kwargs)
        receipts.append(receipt)
        return receipt

    with patch.object(client, method, side_effect=observe):
        yield receipts


def completed_positions(receipts: list[UpdateResult]) -> list[int]:
    """Require completed receipts with native positions for this control."""
    positions = []
    for receipt in receipts:
        assert receipt.status is UpdateStatus.COMPLETED
        assert receipt.operation_id is not None
        positions.append(receipt.operation_id)
    return positions


def point_versions(
    client: QdrantClient, collection: str, native_id: str
) -> tuple[int, int]:
    """Compare an exact point's version in scored and unscored native reads."""
    by_id = Filter(must=[HasIdCondition(has_id=[native_id])])
    dimension = PROFILE["embedding"]["dimensions"]
    (scored,) = client.query_points(
        collection_name=collection,
        query=[1.0] + [0.0] * (dimension - 1),
        query_filter=by_id,
        limit=1,
        with_payload=False,
    ).points
    (unscored,) = client.query_points(
        collection_name=collection,
        query_filter=by_id,
        limit=1,
        with_payload=False,
    ).points
    assert scored.id == unscored.id == native_id
    return scored.version, unscored.version

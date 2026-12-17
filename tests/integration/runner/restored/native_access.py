"""Verify native write and recall on a protected Runner copy."""

import os
import sys
from collections.abc import Callable
from contextlib import closing
from http.server import HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from benchmark_agent.memory.store import connect_store
from benchmark_agent.profile import PROFILE
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import (
    Distance,
    QueryResponse,
    UpdateResult,
    UpdateStatus,
    VectorParams,
)

from runner.restored.provider_entry import (
    _NATIVE_PORT,
    _PROVIDER_PORT,
    Provider,
    _verify_before_start,
)

_CREDENTIAL = Path("/run/native-access")
_RECALL_SCOPE = "protected-recall"
_RECALL_BODY = "The north entrance opens at eleven."


def _expect_denied(operation: Callable[[], object], status: int) -> None:
    """Require an authorization decision from the original Qdrant endpoint."""
    try:
        operation()
    except UnexpectedResponse as error:
        if error.status_code == status:
            return
        raise
    raise RuntimeError(
        "Qdrant accepted an operation outside the protected grant"
    )


def _observe_access(collection: str, client: QdrantClient) -> None:
    """Exercise the actual Mem0 APIs and compare one write and search."""
    params = client.get_collection(collection).config.params
    assert params.shard_number == params.replication_factor == 1
    assert client.count(collection, exact=True).count == 1
    _expect_denied(lambda: client.delete_collection(collection), 403)
    _expect_denied(
        lambda: client.create_collection(
            collection,
            vectors_config=VectorParams(
                size=PROFILE["embedding"]["dimensions"],
                distance=Distance.COSINE,
            ),
        ),
        403,
    )
    assert client.collection_exists(collection)
    native_write: Callable[..., UpdateResult] = client.upsert
    native_search: Callable[..., QueryResponse] = client.query_points
    receipts: list[UpdateResult] = []
    results: list[QueryResponse] = []

    def observe_write(*args: object, **kwargs: object) -> UpdateResult:
        receipt = native_write(*args, **kwargs)
        receipts.append(receipt)
        return receipt

    def observe_search(*args: object, **kwargs: object) -> QueryResponse:
        result = native_search(*args, **kwargs)
        results.append(result)
        return result

    with closing(
        connect_store(
            Path("/native/history.sqlite"),
            f"http://127.0.0.1:{_PROVIDER_PORT}/v1",
            _NATIVE_PORT,
            collection,
            qdrant=client,
        )
    ) as memory:
        with patch.object(
            client, "upsert", side_effect=observe_write
        ) as upsert:
            (added,) = memory.add(
                _RECALL_BODY, user_id=_RECALL_SCOPE, infer=False
            )["results"]
            upsert.assert_called_once()
        with (
            patch.object(
                client, "query_points", side_effect=observe_search
            ) as query,
            patch.object(client, "retrieve", wraps=client.retrieve) as retrieve,
            patch.object(client, "scroll", wraps=client.scroll) as scroll,
            patch.object(
                client, "get_collection", wraps=client.get_collection
            ) as info,
        ):
            (hit,) = memory.search(
                "When does the north entrance open?",
                filters={"user_id": _RECALL_SCOPE},
                top_k=1,
            )["results"]
            query.assert_called_once()
            retrieve.assert_not_called()
            scroll.assert_not_called()
            info.assert_not_called()
    (receipt,) = receipts
    (response,) = results
    (point,) = response.points
    assert receipt.status is UpdateStatus.COMPLETED
    assert (
        receipt.operation_id is not None
        and receipt.operation_id == point.version
    )
    assert added["id"] == str(point.id) == hit["id"]
    assert point.payload is not None and point.payload["data"] == _RECALL_BODY
    assert hit["memory"] == _RECALL_BODY


def main(collection: str, canary: Path) -> None:
    """Verify the guest's confinement and collection-scoped native access."""
    _verify_before_start(canary)
    assert os.statvfs(_CREDENTIAL).f_flag & os.ST_RDONLY
    with closing(
        QdrantClient(host="127.0.0.1", port=_NATIVE_PORT, trust_env=False)
    ) as anonymous:
        _expect_denied(lambda: anonymous.get_collection(collection), 401)
    with (
        HTTPServer(("127.0.0.1", _PROVIDER_PORT), Provider) as provider,
        closing(
            QdrantClient(
                host="127.0.0.1",
                port=_NATIVE_PORT,
                https=False,
                trust_env=False,
                api_key=_CREDENTIAL.read_text(encoding="utf-8").strip(),
            )
        ) as client,
    ):
        thread = Thread(target=provider.serve_forever)
        thread.start()
        try:
            _observe_access(collection, client)
        finally:
            provider.shutdown()
            thread.join()
    print("Protected native recall verified.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))

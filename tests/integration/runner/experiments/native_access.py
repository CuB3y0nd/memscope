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
from benchmark_agent.model.prompt import MEMORY_PREFIX
from benchmark_agent.profile import PROFILE
from memscope import MemScope
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import (
    Distance,
    QueryResponse,
    UpdateResult,
    UpdateStatus,
    VectorParams,
)

from benchmarks.runner.restored.capture_socket import guest_capture
from benchmarks.runner.restored.provider_entry import (
    _NATIVE_PORT,
    _PROVIDER_PORT,
    Provider,
    _verify_before_start,
)

_CREDENTIAL = Path("/run/native-access")
_QUESTION = "When does the north entrance open?"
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

    endpoint = f"http://127.0.0.1:{_PROVIDER_PORT}/v1"
    with (
        closing(
            connect_store(
                Path("/native/history.sqlite"),
                endpoint,
                _NATIVE_PORT,
                collection,
                qdrant=client,
            )
        ) as memory,
        OpenAI(base_url=endpoint, api_key="local", max_retries=0) as model,
        guest_capture(),
    ):
        sdk = MemScope()
        sdk.instrument(memory, model)
        assert sdk.wait_until_ready(4), sdk.issues
        native_write: Callable[..., UpdateResult] = client.upsert
        with patch.object(
            client, "upsert", side_effect=observe_write
        ) as upsert:
            (added,) = memory.add(
                _RECALL_BODY, user_id=_RECALL_SCOPE, infer=False
            )["results"]
            upsert.assert_called_once()
        for changed in (False, True):
            if changed:
                # A separate legitimate metadata change leaves identity,
                # content and Mem0 timestamps unchanged.
                edit = client.set_payload(
                    collection,
                    payload={"reviewed": True},
                    points=[added["id"]],
                    wait=True,
                )
                assert edit.status is UpdateStatus.COMPLETED
            with (
                patch.object(
                    client, "query_points", side_effect=observe_search
                ) as query,
                patch.object(
                    client, "retrieve", wraps=client.retrieve
                ) as retrieve,
                patch.object(client, "scroll", wraps=client.scroll) as scroll,
                patch.object(
                    client, "get_collection", wraps=client.get_collection
                ) as info,
                sdk.task(input=_QUESTION, session_id="review"),
            ):
                result = memory.search(
                    _QUESTION, filters={"user_id": _RECALL_SCOPE}, top_k=1
                )
                (hit,) = result["results"]
                assert hit["id"] == added["id"]
                assert hit["memory"] == _RECALL_BODY
                messages: list[ChatCompletionMessageParam] = [
                    {"role": "user", "content": MEMORY_PREFIX + hit["memory"]},
                    {"role": "user", "content": _QUESTION},
                ]
                with sdk.context(
                    messages,
                    origins=[
                        {
                            "message_index": 0,
                            "span": (
                                len(MEMORY_PREFIX),
                                len(MEMORY_PREFIX + hit["memory"]),
                            ),
                            "sources": [(result, 0)],
                        }
                    ],
                    complete=True,
                ):
                    reply = model.chat.completions.create(
                        model=PROFILE["answer"]["name"], messages=messages
                    )
                    assert (reply.choices[0].message.content or "").endswith(
                        _RECALL_BODY
                    )
                query.assert_called_once()
                retrieve.assert_not_called()
                scroll.assert_not_called()
                info.assert_not_called()
        completions = sdk.finish()
        assert len(completions) == 2
        for completion in completions.values():
            assert completion is not None and completion.delivery == "drained"
            assert completion.known_lost == completion.unconfirmed == 0
    (receipt,) = receipts
    original, later = results
    (point,) = original.points
    (updated,) = later.points
    assert point.id == updated.id and point.version != updated.version
    assert updated.payload is not None and point.payload is not None
    for key in ("data", "created_at", "updated_at"):
        assert point.payload.get(key) == updated.payload.get(key)
    assert receipt.status is UpdateStatus.COMPLETED
    assert (
        receipt.operation_id is not None
        and receipt.operation_id == point.version
    )
    assert added["id"] == str(point.id)
    assert point.payload["data"] == _RECALL_BODY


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

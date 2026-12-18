"""Use the pinned memory adapter with isolated in-process storage."""

from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


@pytest.fixture(autouse=True)
def no_external_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep local provider fixtures independent of the host proxy settings."""
    for proxy in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
        monkeypatch.delenv(proxy.lower(), raising=False)


@pytest.fixture
def native_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator["Memory"]:
    """Open real Mem0 and local Qdrant with deterministic offline embeddings."""
    monkeypatch.setenv("MEM0_TELEMETRY", "false")
    monkeypatch.setenv("MEM0_DIR", str(tmp_path / "mem0"))

    from benchmark_agent.memory.store import connect_store
    from benchmark_agent.profile import PROFILE
    from qdrant_client import QdrantClient

    with (
        closing(QdrantClient(":memory:")) as qdrant,
        closing(
            connect_store(
                tmp_path / "history.sqlite",
                "http://127.0.0.1:1/v1",
                1,
                "sdk-control",
                qdrant=qdrant,
            )
        ) as store,
    ):
        monkeypatch.setattr(
            store.embedding_model,
            "embed",
            lambda *args, **kwargs: [0.05] * PROFILE["embedding"]["dimensions"],
        )
        yield store

"""Bind native clients only after qualifying the observation scope."""

from importlib.metadata import version
from threading import Event
from typing import TYPE_CHECKING

import pytest
from memscope import MemScope
from memscope.configuration import (
    BackendSource,
    Connection,
    Destination,
    Source,
)

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


@pytest.mark.parametrize("distribution", ["mem0ai", "qdrant-client"])
def test_unqualified_distribution_keeps_backend_uninstrumented(
    distribution: str,
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A configured binding cannot declare a different release qualified."""
    sdk, events = recorded
    native_add = native_memory.add

    def installed_version(name: str) -> str:
        return "0.0" if name == distribution else version(name)

    monkeypatch.setattr(
        "memscope.instrumentation.instances.version", installed_version
    )

    assert sdk.instrument(native_memory) is native_memory
    assert sdk.source_of(native_memory) is None
    assert sdk.issues
    assert native_memory.add == native_add
    result = native_memory.add("real write", user_id="test-user", infer=False)
    assert result["results"][0]["memory"] == "real write"
    sdk.finish()
    assert not events


def test_memory_method_cached_during_connection_uses_the_approved_grant(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Attach native methods once and only capture calls made after approval."""
    release = Event()

    def connect(_: Destination) -> Connection:
        if not release.wait(3):
            raise OSError
        return Connection(
            BackendSource(Source("backend", "m" * 30), "mem0", "2.2.1"), None
        )

    monkeypatch.setattr("memscope.client.connect", connect)
    first, competing = MemScope(), MemScope()
    try:
        assert first.instrument(native_memory) is native_memory
        search = native_memory.search
        assert competing.instrument(native_memory) is native_memory
        assert native_memory.search is search
        search("before", filters={"user_id": "test-user"})
        assert not recorded[1]
        release.set()
        assert first.wait_until_ready(2)
        assert competing.wait_until_ready(2)
        assert first.source_of(native_memory) == "backend"
        assert competing.source_of(native_memory) is None
        search("after", filters={"user_id": "test-user"})
    finally:
        release.set()
        first.finish()
        competing.finish()

    assert [event["payload"] for event in recorded[1]] == [
        {"kind": "retrieval", "query": "after", "hits": []}
    ]


def test_rejected_connection_releases_the_native_instances(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed startup does not reserve a memory client in the process."""
    release = Event()

    def reject(_: Destination) -> Connection:
        release.wait(3)
        raise OSError

    monkeypatch.setattr("memscope.client.connect", reject)
    sdk = MemScope()
    try:
        sdk.instrument(native_memory)
        release.set()
        assert not sdk.wait_until_ready(2)
        assert sdk.source_of(native_memory) is None
        authorized, _ = recorded
        authorized.instrument(native_memory)
        assert authorized.source_of(native_memory) == "backend", (
            authorized.issues
        )
    finally:
        release.set()
        sdk.finish()

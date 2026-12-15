"""Provide a deterministic execution and backend capture sink for SDK tests."""

import json
from collections.abc import Iterator
from typing import cast

import pytest
from memscope import MemScope
from memscope.configuration import (
    BackendSource,
    Connection,
    ExecutionSource,
    Source,
)


@pytest.fixture
def capture_input() -> bool:
    """Approve task input capture by default for the test source."""
    return True


@pytest.fixture
def recorded(
    monkeypatch: pytest.MonkeyPatch, capture_input: bool
) -> Iterator[tuple[MemScope, list[dict[str, object]]]]:
    """Install separate deployment credentials and a deterministic HTTP sink."""
    monkeypatch.setenv("MEMSCOPE_URL", "http://127.0.0.1:5700")
    monkeypatch.setenv("MEMSCOPE_SDK_TOKEN", "s" * 30)
    approved = Connection(
        BackendSource(Source("backend", "m" * 30), "mem0", "2.2.1"),
        ExecutionSource(
            Source("execution", "e" * 30), capture_input, True, True
        ),
    )
    events: list[dict[str, object]] = []

    def sink(origin: str, token: str) -> object:
        assert origin == "http://127.0.0.1:5700"
        assert token in {"e" * 30, "m" * 30}

        def send(body: bytes) -> bool:
            events.extend(
                cast("list[dict[str, object]]", json.loads(body)["events"])
            )
            return True

        return send

    monkeypatch.setattr("memscope.client.http_delivery", sink)
    monkeypatch.setattr("memscope.client.connect", lambda _: approved)
    sdk = MemScope()
    assert sdk.wait_until_ready(2), sdk.issues
    yield sdk, events
    assert sdk.finish()["execution"] is not None

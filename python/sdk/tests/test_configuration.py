"""Verify the SDK startup interface and approved-source configuration."""

from threading import Event

import pytest
from memscope import MemScope
from memscope.configuration import (
    Connection,
    Destination,
    ExecutionSource,
    Source,
)


def test_sdk_accepts_a_single_explicit_token() -> None:
    """The application can inject one SDK token without a deployment file."""
    sdk = MemScope(url="http://127.0.0.1:1", token="fixture-sdk-token-for-test")
    try:
        assert sdk.wait_until_ready(2) is False
        assert sdk.status == "unavailable"
    finally:
        sdk.finish()


def test_invalid_explicit_selection_never_contacts_a_different_journal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preserve the original result when the explicit deployment is invalid."""
    monkeypatch.setenv("MEMSCOPE_SDK_TOKEN", "s" * 30)
    sdk = MemScope(url="http://collector.example")
    assert sdk.status == "unavailable"
    original = object()

    @sdk.task
    def task() -> object:
        return original

    assert sdk.instrument(original) is original
    assert task() is original
    assert not sdk.finish()


def test_startup_exchanges_one_token_without_waiting_for_the_journal(
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An application task can complete while the connection is pending."""
    started, release = Event(), Event()
    calls: list[Destination] = []

    def connect(destination: Destination) -> Connection:
        calls.append(destination)
        started.set()
        if not release.wait(2):
            raise OSError
        return Connection(None, ExecutionSource(Source("execution", "e" * 30)))

    monkeypatch.setattr("memscope.client.connect", connect)
    sdk = MemScope()

    @sdk.task
    def run() -> str:
        return "original outcome"

    try:
        assert started.wait(2)
        assert sdk.status == "connecting"
        assert run() == "original outcome"
        assert not recorded[1]
        assert calls == [Destination("http://127.0.0.1:5700", "s" * 30)]
        release.set()
        assert sdk.wait_until_ready(2)
        assert sdk.execution_source == "execution"
    finally:
        release.set()
        sdk.finish()

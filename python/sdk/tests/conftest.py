"""Provide a deterministic execution and backend capture sink for SDK tests."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
from memscope import MemScope


@pytest.fixture
def capture_input() -> bool:
    """Approve task input capture by default for the test source."""
    return True


@pytest.fixture
def recorded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capture_input: bool
) -> Iterator[tuple[MemScope, list[dict[str, object]]]]:
    """Install separate deployment credentials and a deterministic HTTP sink."""
    configuration = tmp_path / "memscope-sdk.toml"
    configuration.write_text(
        "version = 1\n"
        'journal_url = "http://127.0.0.1:5700"\n'
        'target = "qualified-target"\n'
        "[execution]\n"
        'id = "execution"\n'
        'token_env = "TEST_EXECUTION"\n'
        f"capture_input = {str(capture_input).lower()}\n"
        "capture_output = true\n"
        "capture_request = true\n"
        "[backends.memory]\n"
        'id = "backend"\n'
        'token_env = "TEST_BACKEND"\n'
        'adapter = "mem0"\n'
        'version = "2.2.1"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("MEMSCOPE_CONFIG", str(configuration))
    monkeypatch.setenv("TEST_EXECUTION", "e" * 30)
    monkeypatch.setenv("TEST_BACKEND", "m" * 30)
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
    monkeypatch.setattr(
        "memscope.client.check_connection",
        lambda _origin, _source_id, _token: True,
    )
    sdk = MemScope()
    yield sdk, events
    assert sdk.finish()["execution"] is not None

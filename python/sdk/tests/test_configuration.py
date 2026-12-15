"""Verify configuration selection and source-scoped capture grants."""

from pathlib import Path
from threading import Event

import pytest
from memscope import MemScope
from memscope.configuration import Connection

_SETTINGS = """
version = 1
journal_url = "http://127.0.0.1:5700"
target = "reference"
[backends.memory]
id = "memory"
token_env = "TEST_BACKEND_GRANT"
adapter = "mem0"
version = "2.2.1"
[execution]
id = "agent"
token_env = "TEST_EXECUTION_GRANT"
"""


def test_config_uses_only_deployment_credential_references(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Resolve separate write credentials and use the deployment's source IDs."""
    path = tmp_path / "memscope-sdk.toml"
    path.write_text(_SETTINGS, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MEMSCOPE_CONFIG", raising=False)
    backend = "a" * 32
    execution = "b" * 32
    monkeypatch.setenv("TEST_BACKEND_GRANT", backend)
    monkeypatch.setenv("TEST_EXECUTION_GRANT", execution)
    config = Connection.load()
    assert config.target == "reference"
    assert config.execution is not None
    assert config.execution.source.id == "agent"
    assert config.backends["memory"].source.id == "memory"
    assert config.execution.source.token == execution
    assert config.backends["memory"].source.token == backend
    assert backend not in repr(config) and execution not in repr(config)
    assert backend not in path.read_text() and execution not in path.read_text()


def test_invalid_explicit_selection_never_falls_back(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Preserve business calls when the selected deployment cannot be loaded."""
    (tmp_path / "memscope-sdk.toml").write_text(_SETTINGS, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MEMSCOPE_CONFIG", str(tmp_path / "missing.toml"))
    monkeypatch.setenv("TEST_BACKEND_GRANT", "a" * 32)
    monkeypatch.setenv("TEST_EXECUTION_GRANT", "b" * 32)
    sdk = MemScope()
    assert sdk.status == "unavailable"
    original = object()

    @sdk.task
    def task() -> object:
        return original

    assert sdk.instrument(original) is original
    assert task() is original
    assert not sdk.finish()


def test_startup_checks_once_without_waiting_for_the_journal(
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep an outstanding connection check off the capture path."""
    started, release, completed = Event(), Event(), Event()
    calls: list[tuple[str, str, str]] = []

    def confirm(origin: str, source: str, token: str) -> bool:
        calls.append((origin, source, token))
        started.set()
        result = release.wait(2)
        completed.set()
        return result

    monkeypatch.setattr("memscope.client.check_connection", confirm)
    sdk = MemScope()
    try:
        assert started.wait(2)
        assert not completed.is_set()
        assert sdk.status == "configured"
        assert calls == [("http://127.0.0.1:5700", "execution", "e" * 30)]
        assert not recorded[1]
    finally:
        release.set()
        assert completed.wait(2)
        sdk.finish()


@pytest.mark.parametrize(
    ("journal_url", "execution_token", "message"),
    [
        ("http://127.0.0.1:5700", "a" * 32, "distinct"),
        ("http://collector.example", "b" * 32, "loopback"),
    ],
)
def test_rejects_shared_credentials_and_insecure_remote_origins(
    journal_url: str,
    execution_token: str,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Keep the registered destination and role grants explicit."""
    path = tmp_path / "capture.toml"
    path.write_text(
        _SETTINGS.replace("http://127.0.0.1:5700", journal_url),
        encoding="utf-8",
    )
    monkeypatch.setenv("MEMSCOPE_CONFIG", str(path))
    monkeypatch.setenv("TEST_BACKEND_GRANT", "a" * 32)
    monkeypatch.setenv("TEST_EXECUTION_GRANT", execution_token)
    with pytest.raises(ValueError, match=message):
        Connection.load()

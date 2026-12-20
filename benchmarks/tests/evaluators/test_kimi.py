"""Verify the isolated Kimi Code provider and its actual usage boundary."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO, cast

import pytest

from benchmarks.evaluators.providers.kimi import (
    _CONFIG,
    _decision,
    _usage,
    _validate_config,
    request_json,
)

_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}},
    "required": ["verdict"],
    "additionalProperties": False,
}
_MODEL = "kimi-code/kimi-for-coding"


def _wire(home: Path, session: str, usage: dict[str, object]) -> None:
    path = home / f"sessions/workspace/{session}/agents/main/wire.jsonl"
    path.parent.mkdir(parents=True)
    event = {
        "type": "usage.record",
        "agentId": "main",
        "model": _MODEL,
        "usage": usage,
        "usageScope": "turn",
    }
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")


def test_validates_the_nonempty_global_tool_allowlist_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Print-mode auto-approval never turns built-in tools into granted tools."""
    config = tmp_path / "config.toml"
    config.write_text(_CONFIG.read_text())
    commands = []

    def run(command: list[str], **_kwargs: object) -> SimpleNamespace:
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        "benchmarks.evaluators.providers.kimi.subprocess.run", run
    )
    _validate_config(config)
    assert commands == [["kimi", "doctor", "config", str(config)]]

    config.write_text(
        _CONFIG.read_text().replace(
            'enabled = ["mcp__memscope__*"]', "enabled = []"
        )
    )
    with pytest.raises(ValueError, match="global tool allowlist"):
        _validate_config(config)
    assert len(commands) == 1


def test_rejects_ignored_kimi_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A successful doctor exit cannot hide a fallback to default tools."""
    config = tmp_path / "config.toml"
    config.write_text(_CONFIG.read_text())

    def run(command: list[str], **_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            returncode=0,
            stdout="",
            stderr="Unknown top-level key ignored by the v2 engine: tools.",
        )

    monkeypatch.setattr(
        "benchmarks.evaluators.providers.kimi.subprocess.run", run
    )
    with pytest.raises(ValueError, match="rejected"):
        _validate_config(config)


def test_runs_one_fresh_tool_free_turn_with_remote_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Share only OAuth credentials and retain exact remote token buckets."""
    login = tmp_path / "login"
    (login / "credentials").mkdir(parents=True)
    monkeypatch.setenv("KIMI_CODE_HOME", str(login))
    monkeypatch.setenv("MEMSCOPE_READ_TOKEN", "must-not-leak")
    monkeypatch.setenv("DATABASE_URL", "must-not-leak")
    session = "session_6b163b70-57dd-43d2-a212-9ea1cd3d963f"
    homes: list[Path] = []

    def run(command: list[str], **kwargs: object) -> SimpleNamespace:
        env = cast(dict[str, str], kwargs.get("env", os.environ))
        home = Path(env["KIMI_CODE_HOME"])
        if command[:2] == ["kimi", "doctor"]:
            home = Path(command[-1]).parent
            assert command[2:] == ["config", str(home / "config.toml")]
            assert (
                'enabled = ["mcp__memscope__*"]'
                in (home / "config.toml").read_text()
            )
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        homes.append(home)
        assert command[:2] == ["kimi", "--model"]
        assert command[2] == _MODEL
        assert "--agent-file" in command
        assert env["KIMI_MODEL_THINKING_EFFORT"] == "low"
        assert env["KIMI_CODE_SWARM"] == "off"
        assert "MEMSCOPE_READ_TOKEN" not in env
        assert "DATABASE_URL" not in env
        assert home != login
        assert (home / "credentials").is_symlink()
        assert (home / "credentials").resolve() == login / "credentials"
        events = [
            {"role": "meta", "type": "system.version", "version": "2.10.1"},
            {"role": "assistant", "content": '{"verdict":"ok"}'},
            {
                "role": "meta",
                "type": "session.resume_hint",
                "session_id": session,
            },
        ]
        output = cast(BinaryIO, kwargs["stdout"])
        output.write(
            "".join(json.dumps(event) + "\n" for event in events).encode()
        )
        _wire(
            home,
            session,
            {
                "inputOther": 100,
                "inputCacheRead": 20,
                "inputCacheCreation": 3,
                "output": 9,
            },
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(
        "benchmarks.evaluators.providers.kimi.subprocess.run", run
    )
    answer, usage = request_json(
        '{"value":"ok"}',
        "Return the supplied verdict.",
        _SCHEMA,
        model=_MODEL,
        reasoning="low",
        timeout=30,
    )
    assert answer == {"verdict": "ok"}
    assert usage == {
        "method": "kimi_code_oauth",
        "input_tokens": 123,
        "cached_input_tokens": 20,
        "output_tokens": 9,
        "requested_model": _MODEL,
        "reasoning": "low",
    }
    assert len(homes) == 1 and not homes[0].exists()


def test_requires_an_existing_oauth_login(tmp_path: Path) -> None:
    """Do not start a provider process when no login can be shared."""
    previous = os.environ.get("KIMI_CODE_HOME")
    os.environ["KIMI_CODE_HOME"] = str(tmp_path / "missing")
    try:
        with pytest.raises(ValueError, match="OAuth login"):
            request_json(
                "{}",
                "Return a verdict.",
                _SCHEMA,
                model=_MODEL,
                reasoning="low",
                timeout=30,
            )
    finally:
        if previous is None:
            del os.environ["KIMI_CODE_HOME"]
        else:
            os.environ["KIMI_CODE_HOME"] = previous


@pytest.mark.parametrize(
    "event",
    [
        {
            "role": "assistant",
            "content": '{"verdict":"ok"}',
            "tool_calls": [{}],
        },
        {"role": "tool", "type": "tool.call", "content": "unexpected"},
    ],
)
def test_rejects_tool_events(event: dict[str, object]) -> None:
    """A structured answer cannot smuggle tool activity into the turn."""
    events = (
        json.dumps({"role": "assistant", "content": '{"verdict":"ok"}'})
        + "\n"
        + json.dumps(event)
        + "\n"
        + json.dumps(
            {
                "role": "meta",
                "type": "session.resume_hint",
                "session_id": "session",
            }
        )
    ).encode()
    with pytest.raises(ValueError):
        _decision(events, _SCHEMA)


def test_rejects_response_outside_the_schema() -> None:
    """Kimi has no output-schema flag, so Core's provider validates the result."""
    events = (
        b'{"role":"assistant","content":"{\\"verdict\\":\\"ok\\",\\"extra\\":true}"}\n'
        b'{"role":"meta","type":"session.resume_hint","session_id":"session"}\n'
    )
    with pytest.raises(ValueError, match="approved schema"):
        _decision(events, _SCHEMA)


def test_rejects_estimated_usage(tmp_path: Path) -> None:
    """Never report local token estimates as provider-measured accounting."""
    session = "session_6b163b70-57dd-43d2-a212-9ea1cd3d963f"
    _wire(
        tmp_path,
        session,
        {"inputOther": 10, "output": 2, "source": "estimated"},
    )
    with pytest.raises(ValueError, match="estimated or incomplete"):
        _usage(tmp_path, session, _MODEL)

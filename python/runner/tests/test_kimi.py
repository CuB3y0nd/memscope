"""Verify the isolated Kimi Code provider and its actual usage boundary."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO, cast

import pytest
from memscope_runner.workflow.providers.kimi.runtime import (
    _CONFIG,
    _decision,
    _investigation_tools,
    _invoke,
    _usage,
    _validate_config,
    request_investigation,
    request_json,
)

_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}},
    "required": ["verdict"],
    "additionalProperties": False,
}
_MODEL = "kimi-code/k3.1-pro"


def _wire_records(
    home: Path, session: str, usages: list[dict[str, object]]
) -> None:
    path = home / f"sessions/workspace/{session}/agents/main/wire.jsonl"
    path.parent.mkdir(parents=True)
    events = [
        {
            "type": "usage.record",
            "agentId": "main",
            "model": _MODEL,
            "usage": usage,
            "usageScope": "turn",
        }
        for usage in usages
    ]
    path.write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )


def _wire(home: Path, session: str, usage: dict[str, object]) -> None:
    _wire_records(home, session, [usage])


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
        "memscope_runner.workflow.providers.kimi.runtime.subprocess.run", run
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
    config.write_text(
        _CONFIG.read_text().replace(
            "max_steps_per_turn = 32", "max_steps_per_turn = 1"
        )
    )
    with pytest.raises(ValueError, match="step limit"):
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
        "memscope_runner.workflow.providers.kimi.runtime.subprocess.run", run
    )
    with pytest.raises(ValueError, match="rejected"):
        _validate_config(config)


def test_reports_bounded_kimi_process_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep an MCP startup failure actionable without capturing unbounded logs."""
    login = tmp_path / "login"
    (login / "credentials").mkdir(parents=True)
    monkeypatch.setenv("KIMI_CODE_HOME", str(login))

    def run(command: list[str], **kwargs: object) -> SimpleNamespace:
        if command[:2] == ["kimi", "doctor"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        cast(BinaryIO, kwargs["stderr"]).write(b"MCP startup rejected")
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(
        "memscope_runner.workflow.providers.kimi.runtime.subprocess.run", run
    )
    with pytest.raises(ValueError, match="MCP startup rejected"):
        _invoke(
            "Investigate.",
            tmp_path / "agent.md",
            model=_MODEL,
            reasoning="high",
            timeout=30,
        )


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
        "memscope_runner.workflow.providers.kimi.runtime.subprocess.run", run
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


def test_investigation_scopes_mcp_credentials_and_sums_remote_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the MCP child receives Journal grants; Kimi receives neither."""
    login = tmp_path / "login"
    (login / "credentials").mkdir(parents=True)
    monkeypatch.setenv("KIMI_CODE_HOME", str(login))
    session = "session_6b163b70-57dd-43d2-a212-9ea1cd3d963f"

    def run(command: list[str], **kwargs: object) -> SimpleNamespace:
        if command[:2] == ["kimi", "doctor"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        env = cast(dict[str, str], kwargs["env"])
        home = Path(env["KIMI_CODE_HOME"])
        assert "DATABASE_URL" not in env and "MEMSCOPE_READ_TOKEN" not in env
        mcp = json.loads((home / "mcp.json").read_text())
        server = mcp["mcpServers"]["memscope"]
        assert server["deferred"] is False
        assert server["enabledTools"] == [
            "investigation_context",
            "read_linked_evidence",
            "read_published_result",
            "submit_hypothesis",
        ]
        assert server["env"]["DATABASE_URL"] == "postgresql://owner"
        assert server["env"]["MEMSCOPE_READ_TOKEN"] == "secret"
        assert server["env"]["MEMSCOPE_INVESTIGATION_ROUND"] == "2"
        events = [
            {"role": "meta", "type": "system.version", "version": "2.10.1"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "function": {
                            "name": "mcp__memscope__investigation_context"
                        }
                    }
                ],
            },
            {"role": "tool", "content": "context"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"name": "mcp__memscope__submit_hypothesis"}],
            },
            {"role": "assistant", "content": "Done"},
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
        _wire_records(
            home,
            session,
            [
                {"inputOther": 100, "inputCacheRead": 20, "output": 9},
                {"inputOther": 30, "inputCacheCreation": 4, "output": 7},
            ],
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(
        "memscope_runner.workflow.providers.kimi.runtime.subprocess.run", run
    )
    result, usage = request_investigation(
        {
            "investigation": {
                "finding": {"id": "finding", "revision": "3"},
                "round": 2,
            }
        },
        database="postgresql://owner",
        read_token="secret",
        directory=tmp_path,
        native_registration=tmp_path / "missing",
        model=_MODEL,
        reasoning="max",
        timeout=30,
    )
    assert result == {"tools": ["investigation_context", "submit_hypothesis"]}
    assert usage["input_tokens"] == 154
    assert usage["cached_input_tokens"] == 20
    assert usage["output_tokens"] == 16


def test_rejects_unapproved_investigation_tools() -> None:
    """The global MCP wildcard never admits a built-in shell tool."""
    events = (
        b'{"role":"assistant","tool_calls":[{"name":"Bash"}]}\n'
        b'{"role":"meta","type":"session.resume_hint","session_id":"one"}\n'
    )
    with pytest.raises(ValueError, match="unapproved tool"):
        _investigation_tools(events)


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

"""Run isolated Kimi Code reviews and evidence-scoped MCP investigations."""

import json
import os
import shutil
import subprocess
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import ValidationError, validate  # type: ignore[import-untyped]

from memscope_runner.fields import integer, items, record
from memscope_runner.worker import WORKER

_MAX_EVENT_BYTES = 2 * 1024 * 1024
_MAX_WIRE_BYTES = 2 * 1024 * 1024
_MAX_INVESTIGATION_STEPS = 32
_ROOT = Path(__file__).resolve().parents[5]
_CONFIG = _ROOT / "deploy/analyst/kimi.toml"
_REVIEW_AGENT = _ROOT / "deploy/analyst/kimi-agent.md"
_INVESTIGATION_AGENT = _ROOT / "deploy/analyst/kimi-investigator.md"
_TOOLS = (
    "investigation_context",
    "read_linked_evidence",
    "read_published_result",
    "submit_hypothesis",
)
_PROVIDER_ENVIRONMENT = (
    "PATH",
    "HOME",
    "XDG_RUNTIME_DIR",
    "LANG",
    "LC_ALL",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "all_proxy",
    "no_proxy",
)


def _validate_config(config: Path) -> None:
    """Fail closed before auto-approved print mode can inherit any tool."""
    try:
        parsed = tomllib.loads(config.read_text(encoding="utf-8"))
        tools = record(parsed["tools"])
        enabled = tools["enabled"]
        steps = record(parsed["loop_control"])["max_steps_per_turn"]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as error:
        raise ValueError(
            "Kimi Code global tool allowlist is unavailable"
        ) from error
    if enabled != ["mcp__memscope__*"]:
        raise ValueError("Kimi Code global tool allowlist is not restricted")
    if steps != _MAX_INVESTIGATION_STEPS:
        raise ValueError("Kimi Code investigation step limit is not bounded")
    checked = subprocess.run(
        ["kimi", "doctor", "config", str(config)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
        timeout=30,
    )
    diagnostics = f"{checked.stdout}{checked.stderr}".lower()
    invalid = (
        "unknown top-level key",
        "ignored invalid config",
        "unknown field",
        "unrecognized key",
    )
    if checked.returncode or any(item in diagnostics for item in invalid):
        raise ValueError("Kimi Code rejected the dedicated tool configuration")


@contextmanager
def _session() -> Iterator[tuple[Path, Path, dict[str, str]]]:
    """Share only the OAuth credential directory with a fresh temporary home."""
    credentials_home = Path(
        os.environ.get("KIMI_CODE_HOME", Path.home() / ".kimi-code")
    )
    credentials = credentials_home / "credentials"
    if not credentials.is_dir():
        raise ValueError("Kimi Code OAuth login is unavailable")
    environment = {
        key: os.environ[key]
        for key in _PROVIDER_ENVIRONMENT
        if key in os.environ
    }
    with TemporaryDirectory(prefix="memscope-kimi-") as directory:
        root = Path(directory)
        work = root / "work"
        home = root / "home"
        work.mkdir()
        home.mkdir()
        shutil.copyfile(_CONFIG, home / "config.toml")
        _validate_config(home / "config.toml")
        (home / "credentials").symlink_to(credentials, target_is_directory=True)
        environment.update(
            KIMI_CODE_HOME=str(home),
            KIMI_CODE_NO_AUTO_UPDATE="1",
            KIMI_DISABLE_TELEMETRY="1",
            KIMI_CODE_BUILTIN_PRODUCT_SKILLS="off",
            KIMI_CODE_SWARM="off",
            KIMI_CODE_WATCH="off",
        )
        yield root, home, environment


def _invoke(
    prompt: str,
    agent: Path,
    *,
    model: str,
    reasoning: str,
    timeout: int,
    mcp: dict[str, object] | None = None,
) -> tuple[bytes, dict[str, object]]:
    """Start one fresh print-mode session and retain its bounded event stream."""
    with _session() as (root, home, environment):
        if mcp is not None:
            (home / "mcp.json").write_text(
                json.dumps(mcp, ensure_ascii=False), encoding="utf-8"
            )
        environment["KIMI_MODEL_THINKING_EFFORT"] = reasoning
        events = root / "events.jsonl"
        diagnostics = root / "stderr.log"
        with events.open("wb") as output, diagnostics.open("wb") as errors:
            call = subprocess.run(
                [
                    "kimi",
                    "--model",
                    model,
                    "--prompt",
                    prompt,
                    "--agent-file",
                    str(agent),
                    "--output-format",
                    "stream-json",
                ],
                cwd=root / "work",
                env=environment,
                stdout=output,
                stderr=errors,
                check=False,
                timeout=timeout,
            )
        if call.returncode:
            with diagnostics.open("rb") as data:
                detail = data.read(4097).decode("utf-8", errors="replace")
            if len(detail) > 4096:
                detail = detail[:4096] + "…"
            raise ValueError(
                f"The dedicated Kimi Code turn failed: {detail.strip()}"
            )
        with events.open("rb") as data:
            captured = data.read(_MAX_EVENT_BYTES + 1)
        if len(captured) > _MAX_EVENT_BYTES:
            raise ValueError("Kimi Code events exceed the capture limit")
        session_id = _session_id(captured)
        usage = _usage(home, session_id, model)
    return captured, {
        **usage,
        "requested_model": model,
        "reasoning": reasoning,
    }


def request_json(
    prompt: str,
    instructions_text: str,
    output_schema: object,
    *,
    model: str,
    reasoning: str,
    timeout: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Return one schema-checked, tool-free response and remote usage."""
    request = (
        f"Approved instructions:\n{instructions_text}\n\n"
        "Required JSON response schema:\n"
        f"{json.dumps(output_schema, ensure_ascii=False)}\n\n"
        f"Bounded evidence payload (JSON):\n{prompt}"
    )
    events, usage = _invoke(
        request,
        _REVIEW_AGENT,
        model=model,
        reasoning=reasoning,
        timeout=timeout,
    )
    answer, _ = _decision(events, output_schema)
    return answer, usage


def request_investigation(
    grant: dict[str, object],
    *,
    database: str,
    read_token: str,
    directory: Path,
    native_registration: Path,
    model: str,
    reasoning: str,
    timeout: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Expose only the reserved Finding's four MCP tools to one Kimi session."""
    investigation = record(grant["investigation"])
    environment = {
        "DATABASE_URL": database,
        "MEMSCOPE_READ_TOKEN": read_token,
        "MEMSCOPE_INVESTIGATION": json.dumps(
            investigation["finding"], ensure_ascii=False
        ),
        "MEMSCOPE_INVESTIGATION_ROUND": str(integer(investigation["round"])),
    }
    if native_registration.is_file():
        environment["MEMSCOPE_NATIVE_REGISTRATION"] = str(native_registration)
    mcp: dict[str, object] = {
        "mcpServers": {
            "memscope": {
                "command": str(
                    WORKER.with_name("memscope-investigation").resolve()
                ),
                "cwd": str(directory),
                "env": environment,
                "deferred": False,
                "enabledTools": list(_TOOLS),
                "startupTimeoutMs": 30000,
                "toolTimeoutMs": 30000,
            }
        }
    }
    events, usage = _invoke(
        "Investigate this finding. Start with investigation_context and end after submitting the supported hypothesis.",
        _INVESTIGATION_AGENT,
        model=model,
        reasoning=reasoning,
        timeout=timeout,
        mcp=mcp,
    )
    return {"tools": _investigation_tools(events)}, usage


def _session_id(events: bytes) -> str:
    """Require exactly one fresh session hint in a bounded event stream."""
    session_id = None
    for line in events.splitlines():
        event = record(json.loads(line))
        if (
            event.get("role") == "meta"
            and event.get("type") == "session.resume_hint"
        ):
            candidate = event.get("session_id")
            if session_id is not None or not isinstance(candidate, str):
                raise ValueError("Expected one fresh Kimi Code session")
            session_id = candidate
    if session_id is None:
        raise ValueError("Kimi Code session identity is unavailable")
    return session_id


def _decision(
    events: bytes, output_schema: object
) -> tuple[dict[str, object], str]:
    """Accept one structured response without any tool activity."""
    message = None
    session_id = None
    for line in events.splitlines():
        event = record(json.loads(line))
        role = event.get("role")
        kind = event.get("type")
        if role == "assistant":
            content = event.get("content")
            if (
                message is not None
                or not isinstance(content, str)
                or event.get("tool_calls")
            ):
                raise ValueError("Expected one structured Kimi Code response")
            message = record(json.loads(content))
            try:
                validate(message, output_schema)
            except ValidationError as error:
                raise ValueError(
                    "Kimi Code response does not match the approved schema"
                ) from error
        elif role == "meta" and kind == "session.resume_hint":
            candidate = event.get("session_id")
            if session_id is not None or not isinstance(candidate, str):
                raise ValueError("Expected one fresh Kimi Code session")
            session_id = candidate
        elif role != "meta" or kind != "system.version":
            raise ValueError("Unexpected tool or event in the Kimi Code turn")
    if message is None or session_id is None:
        raise ValueError(
            "Kimi Code response or session identity is unavailable"
        )
    return message, session_id


def _investigation_tools(events: bytes) -> list[str]:
    """Accept only the admitted MemScope MCP calls in the recorded stream."""
    calls: list[str] = []
    for line in events.splitlines():
        event = record(json.loads(line))
        role = event.get("role")
        kind = event.get("type")
        if role == "assistant":
            for raw in items(event.get("tool_calls", [])):
                call = record(raw)
                name = call.get("name")
                if name is None and isinstance(call.get("function"), dict):
                    name = record(call["function"]).get("name")
                if name not in tuple(
                    f"mcp__memscope__{tool}" for tool in _TOOLS
                ):
                    raise ValueError("Kimi Code attempted an unapproved tool")
                calls.append(str(name).removeprefix("mcp__memscope__"))
        elif role == "tool":
            continue
        elif role != "meta" or kind not in (
            "system.version",
            "session.resume_hint",
        ):
            raise ValueError("Unexpected event in the Kimi Code investigation")
    if (
        not calls
        or calls[0] != "investigation_context"
        or "submit_hypothesis" not in calls
        or len(calls) > _MAX_INVESTIGATION_STEPS
    ):
        raise ValueError(
            "Kimi Code did not complete the admitted investigation"
        )
    return calls


def _usage(home: Path, session_id: str, model: str) -> dict[str, object]:
    """Sum only this ephemeral session's complete remote model requests."""
    wires = list(home.glob(f"sessions/*/{session_id}/agents/main/wire.jsonl"))
    if len(wires) != 1:
        raise ValueError("Kimi Code usage evidence is unavailable")
    with wires[0].open("rb") as data:
        captured = data.read(_MAX_WIRE_BYTES + 1)
    if len(captured) > _MAX_WIRE_BYTES:
        raise ValueError("Kimi Code session evidence exceeds the capture limit")
    totals = {"other": 0, "cached": 0, "creation": 0, "output": 0}
    records = 0
    for line in captured.splitlines():
        event = record(json.loads(line))
        if event.get("type") != "usage.record":
            continue
        records += 1
        if (
            records > 128
            or event.get("agentId") != "main"
            or event.get("usageScope") != "turn"
            or event.get("model") != model
        ):
            raise ValueError("Kimi Code returned an unrelated usage scope")
        usage = record(event["usage"])
        if usage.get("source", "remote") != "remote":
            raise ValueError("Kimi Code usage is estimated or incomplete")
        values = {
            "other": integer(usage["inputOther"]),
            "cached": integer(usage.get("inputCacheRead", 0)),
            "creation": integer(usage.get("inputCacheCreation", 0)),
            "output": integer(usage["output"]),
        }
        if min(values.values()) < 0:
            raise ValueError("Kimi Code returned negative token accounting")
        for key, value in values.items():
            totals[key] += value
    if not records:
        raise ValueError("Kimi Code usage evidence is unavailable")
    return {
        "method": "kimi_code_oauth",
        "input_tokens": totals["other"] + totals["cached"] + totals["creation"],
        "cached_input_tokens": totals["cached"],
        "output_tokens": totals["output"],
    }

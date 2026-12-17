"""Request an independent candidate from an explicit Codex subscription run."""

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from benchmarks.evaluators.semantic.prompt import SCHEMA, SYSTEM, predicate_text
from benchmarks.evaluators.semantic.shared_entailment import (
    INSTRUCTIONS,
    RESPONSE_SCHEMA,
    REVIEW_GUIDANCE,
    Candidate,
    candidates,
    encode,
)
from benchmarks.evaluators.semantic.terra import MODEL
from benchmarks.inputs.json_fields import integer, items, record

_MAX_EVENT_BYTES = 512 * 1024
MAX_INPUT_BYTES = 128 * 1024
_TURN_SECONDS = 90
_SCHEMA = {
    **SCHEMA,
    "properties": {**record(SCHEMA["properties"]), "basis": {"type": "string"}},
    "required": [*items(SCHEMA["required"]), "basis"],
}
_PROVIDER_ENVIRONMENT = (
    "PATH",
    "HOME",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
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


class InvalidCandidate(ValueError):
    """A metered turn whose response cannot supply a candidate."""

    def __init__(self, reason: str, usage: dict[str, object]) -> None:
        """Retain the reported usage for the unsuccessful turn."""
        super().__init__(reason)
        self.usage = usage


@dataclass(frozen=True)
class CodexSubscriptionReview:
    """Use one fresh tool-disabled Terra turn for each exact predicate."""

    reasoning: Literal["low", "medium"] = "low"

    def decide(self, predicate: object) -> tuple[object, dict[str, object]]:
        """Send only the predicate, check the output boundary and retain usage."""
        evidence, _ = predicate_text(predicate, max_bytes=MAX_INPUT_BYTES)
        response, usage = self._turn(
            evidence,
            SYSTEM + REVIEW_GUIDANCE,
            _SCHEMA,
        )
        basis = response.pop("basis", None)
        if (
            not isinstance(basis, str)
            or not basis.strip()
            or len(basis.encode()) > 2048
        ):
            raise InvalidCandidate(
                "Codex did not supply a bounded basis", usage
            )
        return response, {**usage, "basis": basis}

    def decide_shared(
        self, premises: tuple[str, ...], claims: tuple[str, ...]
    ) -> tuple[tuple[Candidate, ...], dict[str, object]]:
        """Evaluate a bounded set of claims with an exact shared extraction input."""
        response, usage = self._turn(
            encode(premises, claims), INSTRUCTIONS, RESPONSE_SCHEMA
        )
        try:
            decisions = candidates(
                response, slots=len(premises), count=len(claims)
            )
        except ValueError as error:
            raise InvalidCandidate(str(error), usage) from error
        return decisions, usage

    def _turn(
        self, evidence: str, instructions_text: str, output_schema: object
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Run the existing isolated provider turn on bounded evidence."""
        if len(evidence.encode("utf-8")) > MAX_INPUT_BYTES:
            raise ValueError("The evaluation input exceeds its byte limit")
        environment = {
            key: os.environ[key]
            for key in _PROVIDER_ENVIRONMENT
            if key in os.environ
        }
        with TemporaryDirectory(prefix="memscope-semantic-") as directory:
            work = Path(directory)
            schema = work / "decision.json"
            schema.write_text(json.dumps(output_schema), encoding="utf-8")
            instructions = work / "instructions.txt"
            instructions.write_text(
                instructions_text,
                encoding="utf-8",
            )
            events = work / "events.jsonl"
            with events.open("wb") as output:
                call = subprocess.run(
                    [
                        "codex",
                        "--ask-for-approval",
                        "never",
                        "exec",
                        "--ignore-user-config",
                        "--sandbox",
                        "read-only",
                        "--skip-git-repo-check",
                        "--ephemeral",
                        "--disable",
                        "shell_tool",
                        "--disable",
                        "shell_snapshot",
                        "--disable",
                        "hooks",
                        "--disable",
                        "tool_suggest",
                        "-c",
                        'web_search="disabled"',
                        "-c",
                        "project_doc_max_bytes=0",
                        "-c",
                        "skills.include_instructions=false",
                        "-c",
                        f"model_instructions_file={json.dumps(str(instructions))}",
                        "-c",
                        f'model_reasoning_effort="{self.reasoning}"',
                        "--model",
                        MODEL,
                        "--output-schema",
                        str(schema),
                        "--json",
                        "-",
                    ],
                    cwd=work,
                    env=environment,
                    input=(
                        "Evaluate the following entailment data.\n" + evidence
                    ).encode(),
                    stdout=output,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=_TURN_SECONDS,
                )
            if call.returncode:
                raise ValueError("The dedicated Codex Terra turn failed")
            with events.open("rb") as data:
                captured = data.read(_MAX_EVENT_BYTES + 1)
            if len(captured) > _MAX_EVENT_BYTES:
                raise ValueError(
                    "Codex evaluation events exceed the capture limit"
                )
        answer, usage = _decision(captured)
        return answer, {**usage, "reasoning": self.reasoning}


def _decision(events: bytes) -> tuple[dict[str, object], dict[str, object]]:
    """Accept one completed agent response from a turn with no tool calls."""
    message = None
    usage = None
    for line in events.splitlines():
        event = record(json.loads(line))
        kind = event["type"]
        if kind in ("error", "turn.failed"):
            raise ValueError("The Codex attempt did not complete cleanly")
        if kind in ("item.started", "item.updated", "item.completed"):
            item = record(event["item"])
            if item["type"] not in ("reasoning", "agent_message"):
                raise ValueError(
                    f"Unexpected semantic turn item type: {item['type']}"
                )
            if kind == "item.completed" and item["type"] == "agent_message":
                if message is not None or not isinstance(item["text"], str):
                    raise ValueError("Expected one structured Codex response")
                message = json.loads(item["text"])
        elif kind == "turn.completed":
            if usage is not None:
                raise ValueError("Expected one completed semantic turn")
            usage = record(event["usage"])
    if message is None or usage is None:
        raise ValueError("Codex response or token accounting is unavailable")
    return record(message), {
        "method": "codex_subscription",
        "requested_model": MODEL,
        "input_tokens": integer(usage["input_tokens"]),
        "cached_input_tokens": integer(usage["cached_input_tokens"]),
        "output_tokens": integer(usage["output_tokens"]),
    }

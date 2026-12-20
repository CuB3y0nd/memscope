"""Qualify native Agents SDK turns, sessions, and Bash dispatch."""

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import cast

import pytest
from agents import set_tracing_disabled
from agents.exceptions import UserError
from benchmark_agent.application import _TASK_TIMEOUT, BenchmarkAgent
from benchmark_agent.memory.store import Memory
from benchmark_agent.model.bash import Bash, SandboxError
from benchmark_agent.model.client import MODEL_TIMEOUT, answer_client
from benchmark_agent.model.prompt import (
    INSTRUCTIONS,
    MEMORY_PREFIX,
    TOOL_INSTRUCTIONS,
)
from benchmark_agent.profile import PROFILE
from benchmark_agent.protocol import TaskRequest
from httpx2 import AsyncClient, MockTransport, Request, Response, Timeout
from openai import AsyncOpenAI

from memscope import MemScope


class _Memory:
    """Supply a native-shaped recall for checking the actual wire messages."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.text = "The blue box is labelled ORBIT-419."

    def search(
        self, question: str, *, filters: dict[str, str], top_k: int
    ) -> object:
        """Remember the exact query and return the one known hit."""
        assert top_k == 3
        self.calls.append((question, filters))
        return {"results": [{"id": "record", "memory": self.text}]}


@pytest.fixture(autouse=True)
def disable_tracing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use native Agents SDK without the tracing export or terminal proxies."""
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.lower(), raising=False)
    set_tracing_disabled(True)


def _task(
    key: str, question: str, session: str, *, history: str = "history"
) -> TaskRequest:
    return TaskRequest(
        key,
        history,
        session,
        date(2024, 4, 28),
        key,
        question,
        {
            "request_id": key,
            "question": question,
            "reference_date": "2024-04-28",
        },
    )


def _completion(
    message: dict[str, object], *, reason: str = "stop"
) -> Response:
    """Return one native completion so the real SDK converts the response."""
    return Response(
        200,
        json={
            "id": "chatcmpl-test",
            "created": 0,
            "object": "chat.completion",
            "model": PROFILE["answer"]["name"],
            "choices": [
                {"index": 0, "finish_reason": reason, "message": message}
            ],
        },
    )


def _client(transport: MockTransport) -> AsyncOpenAI:
    """Use the actual native client with only its network peer simulated."""
    return AsyncOpenAI(
        api_key="local",
        base_url="http://127.0.0.1:8080/v1",
        max_retries=0,
        http_client=AsyncClient(transport=transport, trust_env=False),
    )


def test_local_answer_deadline_covers_the_walkthrough_read_budget() -> None:
    """A slow real response must not time out before the replay reader."""
    client = answer_client("http://127.0.0.1:8080/v1")
    assert client.timeout == Timeout(180, connect=5)
    assert _TASK_TIMEOUT == MODEL_TIMEOUT == 180


def test_sqlite_session_keeps_legal_history_without_caching_recall(
    tmp_path: Path,
) -> None:
    """Reuse one conversation, isolate other sessions and attempts, and refresh recall."""
    frames: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        assert request.url.path == "/v1/chat/completions"
        frames.append(json.loads(request.content))
        return _completion(
            {"role": "assistant", "content": "A recorded answer."}
        )

    async def run() -> None:
        memory = _Memory()
        async with _client(MockTransport(send)) as client:
            app = BenchmarkAgent(
                cast("Memory", memory),
                client,
                MemScope(),
                tmp_path / "one.sqlite",
                historical_dates=True,
            )
            assert await app.handle(
                _task("first", "First question?", "topic/shared")
            ) == {"answer": "A recorded answer."}
            memory.text = "The label is now COBALT-560."
            await app.handle(_task("follow", "What changed?", "topic/shared"))
            await app.handle(
                _task("other", "Independent question?", "isolated")
            )
            await app.handle(
                _task(
                    "collision",
                    "Different history?",
                    "shared",
                    history="history/topic",
                )
            )
            fresh = BenchmarkAgent(
                cast("Memory", memory),
                client,
                MemScope(),
                tmp_path / "two.sqlite",
                historical_dates=True,
            )
            await fresh.handle(
                _task("fresh", "Restored question?", "topic/shared")
            )
        primary = {"user_id": "history", "history_id": "history"}
        assert memory.calls == [
            ("First question?", primary),
            ("What changed?", primary),
            ("Independent question?", primary),
            (
                "Different history?",
                {"user_id": "history/topic", "history_id": "history/topic"},
            ),
            ("Restored question?", primary),
        ]

    asyncio.run(run())
    first, follow, other, collision, fresh = frames
    for frame in frames:
        assert "tools" not in frame and frame["store"] is False
        messages = cast("list[dict[str, object]]", frame["messages"])
        assert messages[0] == {"role": "system", "content": INSTRUCTIONS}
    first_messages = cast("list[dict[str, object]]", first["messages"])
    assert first_messages[1] == {
        "role": "user",
        "content": MEMORY_PREFIX + "The blue box is labelled ORBIT-419.",
    }
    follow_messages = json.dumps(follow["messages"])
    assert "First question?" in follow_messages
    assert "A recorded answer." in follow_messages
    assert "2024-04-28" in follow_messages
    assert (
        "COBALT-560" in follow_messages and "ORBIT-419" not in follow_messages
    )
    for frame in (other, collision, fresh):
        assert "First question?" not in json.dumps(frame["messages"])
        assert "A recorded answer." not in json.dumps(frame["messages"])


@pytest.mark.parametrize("fails", [False, True])
def test_native_tool_call_obeys_the_grant_and_uses_the_exact_result(
    tmp_path: Path, fails: bool
) -> None:
    """The native SDK runs Bash through its socket and keeps real failures."""
    frames: list[dict[str, object]] = []
    calls: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        frames.append(json.loads(request.content))
        if len(frames) == 1:
            return _completion(
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_bash",
                            "type": "function",
                            "function": {
                                "name": "bash",
                                "arguments": '{"command":"printf 42"}',
                            },
                        }
                    ],
                },
                reason="tool_calls",
            )
        return _completion({"role": "assistant", "content": "42"})

    async def sandbox(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        calls.append(json.loads(await reader.readline()))
        result = (
            {"error": "timed_out"}
            if fails
            else {"exit_code": 0, "stdout": "42", "stderr": ""}
        )
        writer.write(json.dumps(result).encode() + b"\n")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    async def run() -> None:
        path = tmp_path / "bash.sock"
        async with (
            await asyncio.start_unix_server(sandbox, path),
            _client(MockTransport(send)) as client,
        ):
            app = BenchmarkAgent(
                cast("Memory", _Memory()),
                client,
                MemScope(),
                tmp_path / "session.sqlite",
                historical_dates=True,
                bash=Bash(path),
            )
            task = _task("tool", "Use Bash.", "isolated")
            if fails:
                with pytest.raises(UserError) as error:
                    await app.handle(task)
                assert isinstance(cause := error.value.__cause__, SandboxError)
                assert "timed_out" in str(cause)
            else:
                assert await app.handle(task) == {"answer": "42"}

    asyncio.run(run())
    assert calls == [{"command": "printf 42", "timeout_ms": 30_000}]
    assert len(frames) == (1 if fails else 2)
    for frame in frames:
        messages = cast("list[dict[str, object]]", frame["messages"])
        assert messages[0] == {
            "role": "system",
            "content": f"{INSTRUCTIONS}\n\n{TOOL_INSTRUCTIONS}",
        }
    if not fails:
        messages = cast("list[dict[str, object]]", frames[1]["messages"])
        assert [item for item in messages if item["role"] == "tool"] == [
            {
                "role": "tool",
                "tool_call_id": "call_bash",
                "content": "Exit code: 0\nStandard output:\n42\nStandard error:\n",
            }
        ]

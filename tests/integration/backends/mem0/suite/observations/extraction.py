"""Observe Mem0's existing Ollama traffic during disposable integration checks."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, cast

from httpx import Client, Response
from replay.ingestion import ingest
from replay.memory.store import Memory
from replay.protocol import IngestRequest, Message

from benchmarks.evaluators.extraction import extraction_count
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.schema import History, TaskInput, source_datetime
from suite.observations.observer import Captured, observe_native


@dataclass(frozen=True)
class ExtractionResponse:
    """The original response and optionally the submitted extraction request."""

    http_status: int
    finish: str | None = None
    content: str | None = None
    input_tokens: int | None = None
    generated_tokens: int | None = None
    request: bytes | None = None

    def summary(self) -> dict[str, object]:
        """Report completion, token counts, and schema validity."""
        count = (
            extraction_count(self.content) if self.content is not None else None
        )
        return {
            "http_status": self.http_status,
            "finish": self.finish,
            "input_tokens": self.input_tokens,
            "generated_tokens": self.generated_tokens,
            "returned_records": count,
            "schema_valid": count is not None
            if self.content is not None
            else None,
        }


def _token_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


@contextmanager
def observe_extraction_responses(
    store: Memory, *, include_request: bool = False
) -> Iterator[list[ExtractionResponse]]:
    """Read buffered chat traffic without changing its contents.

    Args:
        store: Disposable Mem0 instance under test.
        include_request: Retain the already buffered request body in test memory.

    Yields:
        The observations made while the hook is installed.
    """
    responses: list[ExtractionResponse] = []

    def observe(response: Response) -> None:
        if response.request.url.path != "/api/chat":
            return
        request = response.request.content if include_request else None
        captured = ExtractionResponse(response.status_code, request=request)
        if response.is_success:
            response.read()
            body: dict[str, object] = {}
            content = None
            try:
                body = record(response.json())
                content = text(record(body["message"])["content"])
            except KeyError, ValueError, RecursionError:
                # The native client still receives the original response.
                pass
            finish = body.get("done_reason")
            captured = replace(
                captured,
                finish=finish if isinstance(finish, str) else None,
                content=content,
                input_tokens=_token_count(body.get("prompt_eval_count")),
                generated_tokens=_token_count(body.get("eval_count")),
            )
        responses.append(captured)

    # The pinned Mem0 adapter holds Ollama's synchronous HTTPX client here.
    client: Client = store.llm.client._client
    client.event_hooks["response"].append(observe)
    try:
        yield responses
    finally:
        client.event_hooks["response"].remove(observe)


def probe_extraction(
    store: Memory,
    history: History,
    task: TaskInput,
    model_digests: dict[str, str],
    report: Path,
) -> None:
    """Save each session's response and native writes in a private test report."""
    sessions: list[dict[str, object]] = []
    expected_sessions = [session.session_id for session in history.sessions]
    writes: dict[str, dict[str, str]] = {}
    dropped = 0
    captured = Captured()
    with report.open("x", encoding="utf-8") as output:
        try:
            with observe_native(store) as captured:
                for index, session in enumerate(history.sessions):
                    evidence: dict[str, object] = {
                        "session_id": session.session_id,
                        "responses": [],
                    }
                    sessions.append(evidence)
                    reference_date = (
                        source_datetime(session.original_time).date()
                        if session.original_time
                        else None
                    )
                    messages = []
                    for message in session.messages:
                        role = message.original_role
                        if role != "user" and role != "assistant":
                            raise ValueError(
                                "Unsupported role in native extraction control"
                            )
                        messages.append(
                            Message(
                                cast("Literal['user', 'assistant']", role),
                                message.content,
                                message.original_time,
                                message.speaker,
                            )
                        )
                    request = IngestRequest(
                        f"native-probe-{index}",
                        history.history_id,
                        session.session_id,
                        reference_date,
                        tuple(messages),
                    )
                    with observe_extraction_responses(store) as responses:
                        try:
                            evidence["native_results"] = ingest(store, request)
                        finally:
                            evidence["responses"] = [
                                {
                                    "content": response.content,
                                    **response.summary(),
                                }
                                for response in responses
                            ]
        finally:
            drained = captured.drained
            for event in captured.observations:
                payload = record(event["payload"])
                if payload["kind"] == "mutation":
                    session_writes = writes.setdefault(
                        text(event["session_id"]), {}
                    )
                    session_writes[text(payload["native_id"])] = text(
                        payload["text"]
                    )
            for gap in captured.gaps:
                dropped += (
                    int(text(gap["last_sequence"]))
                    - int(text(gap["first_sequence"]))
                    + 1
                )
            for evidence in sessions:
                evidence["confirmed_writes"] = dict(
                    writes.get(text(evidence["session_id"]), {})
                )
            response_counts_match = len(sessions) == len(
                expected_sessions
            ) and all(
                len(items(evidence["responses"])) == 1 for evidence in sessions
            )
            json.dump(
                {
                    "task_id": task.task_id,
                    "history_id": history.history_id,
                    "model_digests": model_digests,
                    "capture_drained": drained,
                    "dropped_observations": dropped,
                    "response_counts_match": response_counts_match,
                    "expected_session_ids": expected_sessions,
                    "sessions": sessions,
                },
                output,
                indent=2,
            )
            output.write("\n")
    if not drained or dropped:
        raise ValueError("Native write observation coverage is incomplete")
    if not response_counts_match:
        raise ValueError(
            "Expected one Mem0 extraction response per source session"
        )

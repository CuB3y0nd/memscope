"""Observe Mem0's existing Ollama traffic during disposable integration checks."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from httpx import Client, Response
from replay.ingestion import ingest
from replay.memory.store import Memory
from replay.protocol import IngestRequest, parse_request

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.extraction import extraction_count
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.schema import History, TaskInput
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
    """Check the native response and confirmed writes of each ordered batch."""
    batches: list[dict[str, object]] = []
    frames = list(ingestion_requests(history))
    dropped = 0
    captured = Captured()
    with report.open("x", encoding="utf-8") as output:
        try:
            with observe_native(store) as captured:
                for frame in frames:
                    request = parse_request(frame, text(frame["request_id"]))
                    if not isinstance(request, IngestRequest):
                        raise ValueError("Expected a history batch")
                    evidence: dict[str, object] = {
                        "session_id": request.session_id,
                        "reference_date": frame.get("reference_date"),
                        "messages": frame["messages"],
                        "responses": [],
                    }
                    batches.append(evidence)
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
            matched = _link_writes(batches, captured)
            for gap in captured.gaps:
                dropped += (
                    int(text(gap["last_sequence"]))
                    - int(text(gap["first_sequence"]))
                    + 1
                )
            response_counts_match = len(batches) == len(frames) and all(
                len(items(batch["responses"])) == 1 for batch in batches
            )
            json.dump(
                {
                    "task_id": task.task_id,
                    "history_id": history.history_id,
                    "model_digests": model_digests,
                    "capture_drained": drained,
                    "dropped_observations": dropped,
                    "response_counts_match": response_counts_match,
                    "expected_batches": len(frames),
                    "operations_matched": matched,
                    "batches": batches,
                },
                output,
                indent=2,
            )
            output.write("\n")
    if not drained or dropped or not matched:
        raise ValueError("Native write observation coverage is incomplete")
    if not response_counts_match:
        raise ValueError(
            "Expected one Mem0 extraction response per application batch"
        )


def _link_writes(batches: list[dict[str, object]], captured: Captured) -> bool:
    """Use one observed extraction per sequential add, never a session-wide join.

    Multiple batches may reuse both session and native record. Preserve repeated
    receipts in order and leave ambiguous observations unassigned.
    """
    calls: list[tuple[str, str]] = []
    writes: dict[tuple[str, str], list[dict[str, str]]] = {}
    for event in captured.observations:
        payload = record(event["payload"])
        if payload["kind"] not in ("mutation", "operation"):
            continue
        key = (text(event["session_id"]), text(event["operation_id"]))
        if payload.get("name") == "extract":
            calls.append(key)
        elif payload["kind"] == "mutation":
            writes.setdefault(key, []).append(
                {
                    "native_id": text(payload["native_id"]),
                    "text": text(payload["text"]),
                }
            )
    if (
        len(calls) != len(batches)
        or len(set(calls)) != len(calls)
        or not all(
            batch["session_id"] == session
            for batch, (session, _) in zip(batches, calls, strict=True)
        )
    ):
        return False
    for batch, key in zip(batches, calls, strict=True):
        batch["operation_id"] = key[1]
        batch["confirmed_writes"] = writes.pop(key, [])
    return not writes

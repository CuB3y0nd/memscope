"""Observe Mem0's existing llama.cpp traffic during disposable integration checks."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from benchmark_agent.ingestion import ingest
from benchmark_agent.memory.store import Memory
from benchmark_agent.protocol import IngestRequest, parse_request
from httpx2 import Client, Response

from backends.mem0.suite.observations.observer import Captured, observe_native
from benchmarks.application import ingestion_requests
from benchmarks.evaluators.fidelity.extraction import extraction_count
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.schema import History, TaskInput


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
        if response.request.url.path != "/v1/chat/completions":
            return
        request = response.request.content if include_request else None
        captured = ExtractionResponse(response.status_code, request=request)
        if response.is_success:
            response.read()
            body: dict[str, object] = {}
            content = None
            choice: dict[str, object] = {}
            try:
                body = record(response.json())
                choice = record(items(body["choices"])[0])
                content = text(record(choice["message"])["content"])
            except KeyError, IndexError, ValueError, RecursionError:
                # The native client still receives the original response.
                pass
            finish = choice.get("finish_reason")
            usage = body.get("usage", {})
            usage = usage if isinstance(usage, dict) else {}
            captured = replace(
                captured,
                finish=finish if isinstance(finish, str) else None,
                content=content,
                input_tokens=_token_count(usage.get("prompt_tokens")),
                generated_tokens=_token_count(usage.get("completion_tokens")),
            )
        responses.append(captured)

    # The pinned Mem0 adapter holds llama.cpp's synchronous HTTPX client here.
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
                    with observe_extraction_responses(
                        store, include_request=True
                    ) as responses:
                        try:
                            evidence["native_results"] = ingest(store, request)
                        finally:
                            evidence["responses"] = [
                                {
                                    "content": response.content,
                                    **response.summary(),
                                    **_compare_frame(frame, response),
                                }
                                for response in responses
                            ]
        finally:
            drained = captured.drained
            matched, unassigned = _link_writes(batches, captured)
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
                    "unassigned_writes": unassigned,
                    "prior_message_dates_qualified": False,
                    "batches": batches,
                },
                output,
                indent=2,
            )
            output.write("\n")
    if not drained or dropped or not matched:
        raise ValueError("Native write observation coverage is incomplete")
    for batch in batches:
        for item in items(batch["responses"]):
            response_details = record(item)
            if response_details["messages_match"] is not True or (
                batch["reference_date"] is not None
                and response_details["dates_match"] is not True
            ):
                raise ValueError(
                    "Native extraction input does not match the application batch"
                )
    if not response_counts_match:
        raise ValueError(
            "Expected one Mem0 extraction response per application batch"
        )


def _link_writes(
    batches: list[dict[str, object]], captured: Captured
) -> tuple[bool, list[dict[str, str]]]:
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
    matched = (
        len(calls) == len(batches)
        and len(set(calls)) == len(calls)
        and all(
            batch["session_id"] == session
            for batch, (session, _) in zip(batches, calls, strict=True)
        )
    )
    if matched:
        for batch, key in zip(batches, calls, strict=True):
            batch["operation_id"] = key[1]
            batch["confirmed_writes"] = writes.pop(key, [])
    return matched and not writes, [
        {"session_id": session, "operation_id": call, **entry}
        for (session, call), entries in writes.items()
        for entry in entries
    ]


def _compare_frame(
    frame: dict[str, object], response: ExtractionResponse
) -> dict[str, bool | None]:
    """Check the actual provider prompt without inferring dates of older turns."""
    result: dict[str, bool | None] = {
        "messages_match": None,
        "dates_match": None,
    }
    if response.request is None:
        return result
    try:
        request = record(json.loads(response.request))
        prompts = [
            text(message["content"])
            for raw in items(request["messages"])
            if (message := record(raw))["role"] == "user"
        ]
        if len(prompts) != 1:
            return result
        prompt = prompts[0]
        start, end = "## New Messages\n", "\n\n## Observation Date\n"
        if prompt.count(start) != 1 or prompt.count(end) != 1:
            return result
        expected = "".join(
            f"{record(turn)['role']}: {record(turn)['content']}\n"
            for turn in items(frame["messages"])
        )
        observed, _, dates = prompt.partition(start)[2].partition(end)
        result["messages_match"] = observed == expected
        if day := frame.get("reference_date"):
            result["dates_match"] = (
                dates.partition("\n\n# Output:")[0]
                == f"{day}\n\n## Current Date\n{day}"
            )
    except KeyError, IndexError, ValueError, RecursionError:
        return result
    return result

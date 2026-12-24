"""Observe Mem0's existing llama.cpp traffic during disposable integration checks."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from benchmark_agent.memory.store import Memory
from httpx2 import Client, Response
from memscope_runner.fields import items, record, text


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Extraction JSON repeats an object field")
    return fields


def _extraction_count(content: str) -> int | None:
    """Check the raw extraction response against the pinned output shape.

    Returns the count for a valid envelope, including zero for an empty memory
    list. Invalid JSON, duplicate fields, and malformed records return None.
    The count measures format compliance.
    """
    try:
        envelope = json.loads(content, object_pairs_hook=_unique_fields)
    except ValueError, RecursionError:
        return None
    if not isinstance(envelope, dict) or set(envelope) != {"memory"}:
        return None
    memories = envelope["memory"]
    if not isinstance(memories, list):
        return None
    required = {"id", "text", "attributed_to"}
    for index, memory in enumerate(memories):
        if (
            not isinstance(memory, dict)
            or memory.keys() - {"linked_memory_ids"} != required
        ):
            return None
        if memory["id"] != str(index) or memory["attributed_to"] not in (
            "user",
            "assistant",
        ):
            return None
        if not isinstance(memory["text"], str) or not memory["text"].strip():
            return None
        links = memory.get("linked_memory_ids", [])
        if not isinstance(links, list) or any(
            not isinstance(link, str) for link in links
        ):
            return None
    return len(memories)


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
            _extraction_count(self.content)
            if self.content is not None
            else None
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

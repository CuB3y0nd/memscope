"""Verify each submitted fragment against the original recall slot."""

import asyncio
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from socketserver import StreamRequestHandler, UnixStreamServer
from threading import Event, Thread
from time import time
from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from httpx2 import Request, Response
from memscope import MemScope, Origin
from memscope.capture.evidence.types import NativeRevision, RecallHit
from memscope.protection import Protection
from openai.types.chat import ChatCompletionMessageParam

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


from .provider import model_reply, openai_client


@pytest.mark.parametrize(
    "case",
    [
        "match",
        "passed",
        "later_version",
        "optional",
        "mixed",
        "unknown",
        "expired",
    ],
)
def test_protection_checks_planned_slots_before_starting_the_turn(
    case: str,
    tmp_path: Path,
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use one streamed index for a local decision before running the turn."""
    sdk, events = recorded
    path = tmp_path / "guard.sock"
    release = Event()
    sent = Event()
    body = "The gate is open."
    finding = {"id": "finding", "revision": "1"}
    seed = native_memory.add(body, user_id="subject", infer=False)
    memory = sdk.instrument(native_memory)

    class Publisher(StreamRequestHandler):
        def handle(self) -> None:
            """Publish a snapshot before any planned recalls exist."""
            snapshot = {
                "backend_source": "backend",
                "execution_source": "execution",
                "native_scope": "protected",
                "scope_lifecycle": "first",
                "expires_at_ms": int(time() * 1000)
                + (-1 if case == "expired" else 1000),
                "entries": []
                if case == "optional"
                else [
                    {
                        "native_id": seed["results"][0]["id"],
                        "position": "1",
                        "body_sha256": sha256(body.encode()).hexdigest(),
                        "finding": None if case == "passed" else finding,
                    }
                ],
            }
            self.wfile.write(json.dumps(snapshot).encode() + b"\n")
            sent.set()
            release.wait(3)

    async def run() -> dict[str, object]:
        with sdk.task(input="Can I enter?", session_id="existing") as task:
            hits = memory.search("gate", filters={"user_id": "subject"})
            # This fixture uses local Qdrant. The native acceptance supplies
            # the version from Qdrant's actual scored server response.
            (original,) = task._recalls
            revision: NativeRevision | None = (
                None
                if case == "unknown"
                else {
                    "native_scope": "protected",
                    "scope_lifecycle": "first",
                    "position": "2" if case == "later_version" else "1",
                }
            )
            hit: RecallHit = {**original.hits[0], "native_revision": revision}
            task._recalls[0] = replace(original, hits=(hit,))
            assert sdk.reviewed_slots(hits, [0]) == (
                [0] if case == "passed" else []
            )
            if case == "optional":
                with sdk.context(
                    [{"role": "user", "content": "The update itself"}],
                    origins=[],
                ):
                    task.record_result("the answer")
                    return {"answer": "the answer"}
            messages = [{"role": "user", "content": body}]
            origins: list[Origin] = [
                {
                    "message_index": 0,
                    "span": (0, len(body)),
                    "sources": [(hits, 0)],
                }
            ]
            if case == "mixed":
                other = memory.search("gate", filters={"user_id": "subject"})
                other_evidence = task._recalls[-1]
                assert revision is not None
                later: NativeRevision = {**revision, "position": "2"}
                another: RecallHit = {
                    **other_evidence.hits[0],
                    "native_revision": later,
                }
                task._recalls[-1] = replace(other_evidence, hits=(another,))
                messages.append({"role": "user", "content": body})
                origins.append(
                    {
                        "message_index": 1,
                        "span": (0, len(body)),
                        "sources": [(other, 0)],
                    }
                )
            with sdk.context(messages, origins=origins):
                task.record_result("the answer")
                return {"answer": "the answer"}

    with UnixStreamServer(str(path), Publisher) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            protection = Protection(path)
            monkeypatch.setattr(sdk, "_protection", protection)
            assert sent.wait(2)
            assert protection.wait_until_ready(0.2) == (case != "expired")
            result = asyncio.run(sdk.task.outcome(run()))
        finally:
            release.set()
            sdk.finish()
            server.shutdown()
            thread.join()

    if case in {"optional", "passed"}:
        assert result == {"answer": "the answer"}
    else:
        expected = (
            "memory_review_pending"
            if case == "match"
            else "memory_review_waiting"
            if case in {"later_version", "mixed"}
            else "memory_review_unavailable"
        )
        held: dict[str, object] = {
            "status": expected,
            "findings": [finding] if case in {"match", "mixed"} else [],
        }
        if expected == "memory_review_waiting" or case == "expired":
            held["unreviewed"] = [
                {
                    "source_id": "backend",
                    "native_id": seed["results"][0]["id"],
                    "revision": {
                        "native_scope": "protected",
                        "scope_lifecycle": "first",
                        "position": "1" if case == "expired" else "2",
                    },
                    "body_sha256": sha256(body.encode()).hexdigest(),
                }
            ]
        assert result == {"held": held}
        assert {
            "kind": "task_result",
            "outcome": "completed",
            "output": {"status": expected},
        } in [event["payload"] for event in events]


def test_recall_preserves_the_native_order_without_inferred_versions(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep each native search's identity and original results in its own event."""
    sdk, events = recorded
    native_search = native_memory.search
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    returns: list[object] = []
    failures: list[Exception] = []

    def search(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        try:
            result = native_search(*args, **kwargs)
        except Exception as error:
            failures.append(error)
            raise
        returns.append(result)
        return result

    monkeypatch.setattr(native_memory, "search", search)
    sdk.instrument(native_memory)
    assert sdk.source_of(native_memory) == "backend", sdk.issues

    first = native_memory.add("first memory", user_id="test-user", infer=False)
    second = native_memory.add(
        "second memory", user_id="test-user", infer=False
    )
    first_id = first["results"][0]["id"]
    second_id = second["results"][0]["id"]
    result = native_memory.search(
        "memory", filters={"user_id": "test-user"}, threshold=0
    )
    repeated = native_memory.search(
        "memory", filters={"user_id": "test-user"}, threshold=0
    )
    with pytest.raises(ValueError, match="filters must contain") as raised:
        native_memory.search("memory", filters={})
    assert raised.value is failures[0]
    assert calls == [
        (("memory",), {"filters": {"user_id": "test-user"}, "threshold": 0}),
        (("memory",), {"filters": {"user_id": "test-user"}, "threshold": 0}),
        (("memory",), {"filters": {}}),
    ]
    assert {hit["id"] for hit in result["results"]} == {first_id, second_id}

    sdk.finish()
    observations = [
        cast("dict[str, object]", event["payload"]) for event in events
    ]
    writes = {
        payload["native_id"]: payload["text"]
        for payload in observations
        if payload["kind"] == "mutation"
    }
    assert writes == {first_id: "first memory", second_id: "second memory"}
    recalls = [
        (event, payload)
        for event, payload in zip(events, observations, strict=True)
        if payload["kind"] == "retrieval"
    ]
    for (_, payload), returned in zip(recalls, (result, repeated), strict=True):
        assert payload["hits"] == [
            {
                "native_id": hit["id"],
                "text": hit["memory"],
                "native_revision": None,
            }
            for hit in returned["results"]
        ]
    operation_ids = {
        str(UUID(cast("str", event["operation_id"]))) for event, _ in recalls
    }
    assert len(operation_ids) == 2
    assert operation_ids.isdisjoint(event["event_id"] for event, _ in recalls)
    assert result is returns[0]
    assert repeated is returns[1]


@pytest.mark.parametrize(
    "change",
    [
        "unchanged",
        "complete",
        "complete_invalid_source",
        "complete_modified_suffix",
        "reorder_before",
        "reorder_after",
        "edit_after",
        "replace_message",
        "change_role",
        "role_at_limit",
        "role_over_limit",
        "edit_in_transport",
    ],
)
def test_context_origin_requires_the_original_native_slot(
    change: str,
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Keep the actual model request when a recall result changes in place."""
    sdk, events = recorded
    requests: list[dict[str, object]] = []
    hits: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        requests.append(json.loads(request.content))
        if change == "edit_in_transport":
            hits[0]["memory"] = "changed after the request was serialized"
        return Response(
            200,
            json=model_reply({"role": "assistant", "content": "answer"}),
        )

    with openai_client("http://127.0.0.1:1/v1", send) as client:
        memory, model = sdk.instrument(native_memory, client)
        for text in ("first memory", "second memory"):
            memory.add(text, user_id="test-user", infer=False)
        with sdk.task(session_id="actual-session"):
            result = memory.search(
                "memory", filters={"user_id": "test-user"}, threshold=0
            )
            hits = result["results"]
            original_ids = [hit["id"] for hit in hits]
            assert len(original_ids) == 2
            if change == "reorder_before":
                hits.reverse()
            fragment = f"Summary of {hits[0]['memory']}"
            role = {
                "role_at_limit": "é" * 32,
                "role_over_limit": "é" * 32 + "x",
            }.get(change, "user")
            messages = [{"role": role, "content": fragment}]
            origin: Origin = {
                "message_index": 0,
                "span": (0, len(fragment)),
                "sources": [(result, 0)],
            }
            if change == "complete_invalid_source":
                origin["sources"].append((object(), 0))
            with sdk.context(
                messages,
                origins=[origin],
                complete=change.startswith("complete"),
            ):
                if change == "complete_modified_suffix":
                    messages[0]["content"] = fragment + " Extra context."
                if change == "replace_message":
                    messages[0] = dict(messages[0])
                if change == "change_role":
                    messages[0]["role"] = "tool"
                if change == "reorder_after":
                    hits.reverse()
                if change == "edit_after":
                    hits[0]["memory"] = "different materialized text"
                assert (
                    model.chat.completions.create(
                        model="test",
                        messages=cast(
                            "list[ChatCompletionMessageParam]", messages
                        ),
                    )
                    .choices[0]
                    .message.content
                    == "answer"
                )

    sdk.finish()
    observations = [
        (event["event_id"], cast("dict[str, object]", event["payload"]))
        for event in events
    ]
    [(recall_id, recall)] = [
        pair for pair in observations if pair[1]["kind"] == "retrieval"
    ]
    [context] = [
        payload
        for _, payload in observations
        if payload["kind"] == "context_use"
    ]
    assert [
        hit["native_id"]
        for hit in cast("list[dict[str, object]]", recall["hits"])
    ] == original_ids
    assert len(requests) == 1
    actual = cast("dict[str, str]", context["request"])
    assert json.loads(actual["text"]) == requests[0]
    if change in {
        "unchanged",
        "edit_in_transport",
        "role_at_limit",
        "complete",
        "complete_invalid_source",
        "complete_modified_suffix",
    }:
        assert context["mapping_coverage"] == (
            "complete" if change == "complete" else "partial"
        )
        assert context["memories"] == [
            {
                "injected": {"status": "available", "text": fragment},
                "sources": [
                    {
                        "source_id": "backend",
                        "event_id": recall_id,
                        "position": 0,
                        "native_id": original_ids[0],
                    }
                ],
            }
        ]
    else:
        assert context["memories"] == []
        assert context["mapping_coverage"] == "unknown"

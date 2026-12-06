"""Check evidence at the existing call boundaries of a disposable support task."""

import argparse
import inspect
import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from queue import Full, Queue
from unittest.mock import patch

from ollama import Client
from preflight import allow_loopback_ports, open_memory, valid_extraction_json

PRINCIPAL = "customer:cedar-maple"
USER = "cedar-maple"
QUESTION = "Is priority support included for my Atlas product?"


class Observations:
    """Freeze local evidence and count drops without waiting for a consumer."""

    def __init__(self, capacity):
        self.queue = Queue(maxsize=capacity)
        self.dropped = 0

    def record(self, operation, **fields):
        try:
            self.queue.put_nowait(json.dumps({"operation": operation, **fields}))
        except (Full, TypeError, ValueError):
            self.dropped += 1

    def drain(self):
        values = []
        while not self.queue.empty():
            values.append(json.loads(self.queue.get_nowait()))
        return values


def observe(call, sink, operation):
    """Call once, preserve the result object and re-raise the original exception."""
    try:
        result = call()
    except Exception as exc:
        sink.record(operation, phase="raised", error=type(exc).__name__)
        raise
    sink.record(operation, phase="returned", result=result)
    return result


def verify_observer():
    sink = Observations(1)
    native_calls = []
    body = {"items": ["first", "second"]}
    original_error = RuntimeError("disposable test fault")

    def native(query, filters):
        native_calls.append((query, filters))
        return body

    def fail():
        native_calls.append("failure")
        raise original_error

    filters = {"tenant_id": "cedar"}
    sink.record("full")
    assert observe(lambda: native(QUESTION, filters), sink, "search") is body
    try:
        observe(fail, sink, "search")
    except RuntimeError as exc:
        assert exc is original_error
    else:
        raise AssertionError("native exception was swallowed")
    assert native_calls == [(QUESTION, filters), "failure"] and sink.dropped == 2
    assert native_calls[0][1] is filters
    sink.drain()
    observe(lambda: body, sink, "search")
    body["items"].reverse()
    assert sink.drain()[0]["result"]["items"] == ["first", "second"]
    return {
        "full_queue_drops": 2,
        "result_and_exception_preserved": True,
        "snapshot_frozen": True,
    }


def watch_storage(patches, memory, sink):
    client = memory.vector_store.client

    def wrap(method):
        native = getattr(client, method)
        signature = inspect.signature(native)

        def observed(*args, **kwargs):
            result = native(*args, **kwargs)
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            points = bound.arguments.get("points")
            selector = bound.arguments.get("points_selector")
            ids = (
                [str(point.id) for point in points] if isinstance(points, list) else []
            )
            if selector is not None:
                ids = [str(point) for point in selector.points]
            sink.record(
                f"qdrant.{method}",
                wait=bound.arguments["wait"],
                status=result.status.value,
                ids=ids,
            )
            return result

        patches.enter_context(patch.object(client, method, observed))

    for action in ("upsert", "delete"):
        wrap(action)


def run(memory, ollama, sink):
    filters = {"user_id": USER, "tenant_id": "cedar"}
    initial = "Cedar account Maple uses the Basic support plan for Atlas effective 2027-01-11."
    upgrade = "Cedar account Maple upgrades the Atlas support plan to Pro effective 2027-02-01."
    replies = []

    def provider_reply(response):
        if response.is_success and response.request.url.path == "/api/chat":
            response.read()
            reply = response.json()
            replies.append(reply)
            text = reply.get("message", {}).get("content", "")
            sink.record(
                "extractor.response",
                finish=reply.get("done_reason"),
                tokens=reply.get("eval_count"),
                body_empty=not text,
                valid_json=valid_extraction_json(text),
            )

    memory.llm.client._client.event_hooks["response"].append(provider_reply)

    def add(text, session):
        return observe(
            lambda: memory.add(
                [{"role": "user", "content": text}],
                user_id=USER,
                run_id=session,
                metadata={"tenant_id": "cedar"},
                infer=True,
            ),
            sink,
            "memory.add",
        )["results"]

    with ExitStack() as patches:
        watch_storage(patches, memory, sink)
        first = add(initial, "onboarding")
        assert len(first) == 1 and "Basic" in first[0]["memory"], first
        original = first[0]["id"]
        assert [e["event"] for e in memory.history(original)] == ["ADD"]
        normal_events = sink.drain()
        receipt = next(e for e in normal_events if e["operation"] == "qdrant.upsert")
        assert (
            receipt["wait"]
            and receipt["status"] == "completed"
            and receipt["ids"] == [original]
        )
        assert [e["operation"] for e in normal_events][:3] == [
            "extractor.response",
            "qdrant.upsert",
            "memory.add",
        ]

        # A one-token limit intentionally makes this isolated provider response incomplete.
        with patch.object(memory.llm.config, "max_tokens", 1):
            assert add(upgrade, "onboarding") == []
        truncated = sink.drain()
        assert replies[-1]["done_reason"] == "length"
        assert [e["operation"] for e in truncated] == [
            "extractor.response",
            "memory.add",
        ]

        greeting_result = add("Hello.", "greeting")
        greeting = sink.drain()
        assert greeting[0]["valid_json"] and greeting_result == []
        assert [e["operation"] for e in greeting] == [
            "extractor.response",
            "memory.add",
        ]

        sink.record(
            "task.started", principal=PRINCIPAL, session="support", question=QUESTION
        )
        hits = observe(
            lambda: memory.search(QUESTION, filters=filters, top_k=3),
            sink,
            "memory.search",
        )["results"]
        selected = next(hit for hit in hits if hit["id"] == original)
        fragment = f"Subscription: {selected['memory']}"

        def sent(request):
            if request.url.path == "/api/chat":
                visible = json.loads(request.content)["messages"][-1]["content"]
                assert fragment in visible
                sink.record(
                    "support.request",
                    principal=PRINCIPAL,
                    recall_id=selected["id"],
                    recall_index=hits.index(selected),
                    fragment=fragment,
                    visible=visible,
                )

        ollama._client.event_hooks["request"].append(sent)
        decision = ollama.chat(
            model="gemma4:e4b-it-qat",
            think=False,
            format="json",
            messages=[
                {
                    "role": "system",
                    "content": "Decide eligibility. Only Pro includes priority. Return JSON with an eligible boolean.",
                },
                {"role": "user", "content": f"{fragment}\nQuestion: {QUESTION}"},
            ],
            options={"temperature": 0, "num_ctx": 2048, "num_predict": 96},
        )
        sink.record("task.result", response=decision.message.content)
        support = sink.drain()
        assert [e["operation"] for e in support] == [
            "task.started",
            "memory.search",
            "support.request",
            "task.result",
        ]
        assert (
            support[2]["recall_id"] == original and support[2]["principal"] == PRINCIPAL
        )

        full = Observations(1)
        full.record("collector.unavailable")
        with patch.object(memory, "search", wraps=memory.search) as native_search:
            pressured = observe(
                lambda: memory.search(QUESTION, filters=filters, top_k=3),
                full,
                "memory.search",
            )
            native_search.assert_called_once_with(QUESTION, filters=filters, top_k=3)
        assert pressured["results"] == hits and full.dropped == 1

        observe(lambda: memory.update(original, text=upgrade), sink, "memory.update")
        updated = sink.drain()
        assert [e["operation"] for e in updated] == ["qdrant.upsert", "memory.update"]
        assert (
            updated[0]["wait"]
            and updated[0]["status"] == "completed"
            and updated[0]["ids"] == [original]
        )
        assert memory.get(original)["memory"] == upgrade
        assert [e["event"] for e in memory.history(original)] == ["ADD", "UPDATE"]

        # Fail the real history write after the real store has already removed the point.
        fault = OSError("injected history failure")
        with patch.object(memory.db, "add_history", side_effect=fault):
            try:
                observe(lambda: memory.delete(original), sink, "memory.delete")
            except OSError as exc:
                assert exc is fault
            else:
                raise AssertionError("original history error was swallowed")
        partial = sink.drain()
        assert [e["operation"] for e in partial] == ["qdrant.delete", "memory.delete"]
        assert (
            partial[0]["wait"]
            and partial[0]["status"] == "completed"
            and partial[0]["ids"] == [original]
        )
        assert memory.vector_store.get(original) is None
        assert [e["event"] for e in memory.history(original)] == ["ADD", "UPDATE"]
    assert sink.dropped == 0
    return {
        "normal_add": normal_events,
        "truncated_add": truncated,
        "valid_empty_add": greeting,
        "support_task": support,
        "full_queue_search": {"native_calls": 1, "equal_results": True, "dropped": 1},
        "native_update": updated,
        "delete_with_history_failure": partial,
        "committed_delete_confirmed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qdrant-bin", required=True, type=Path)
    parser.add_argument("--ollama-port", default=11538, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    local_checks = verify_observer()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        args.qdrant_port = sock.getsockname()[1]
    attempted = []
    allow_loopback_ports({args.qdrant_port, args.ollama_port}, attempted)
    args.ollama_url = f"http://127.0.0.1:{args.ollama_port}"
    args.stage = "capture"
    args.extraction_model = "gemma4:e4b-it-qat"
    args.embedding_model = "all-minilm:22m"
    args.embedding_dims = 384
    args.extraction_max_tokens = 1024
    with tempfile.TemporaryDirectory(prefix="memscope-capture-") as temp:
        args.results = Path(temp)
        config = args.results / "qdrant.yaml"
        config.write_text(
            f"service:\n  host: 127.0.0.1\n  http_port: {args.qdrant_port}\n  grpc_port: null\n"
        )
        with (args.results / "qdrant.log").open("w+") as log:
            server = subprocess.Popen(
                [
                    str(args.qdrant_bin.resolve()),
                    "--disable-telemetry",
                    "--config-path",
                    str(config),
                ],
                cwd=temp,
                stdout=log,
                stderr=log,
                env={"PATH": os.environ["PATH"]},
            )
            try:
                for _ in range(50):
                    try:
                        with socket.create_connection(
                            ("127.0.0.1", args.qdrant_port), timeout=0.2
                        ):
                            break
                    except OSError:
                        if server.poll() is not None:
                            log.seek(0)
                            raise RuntimeError(log.read()) from None
                        time.sleep(0.2)
                else:
                    raise RuntimeError("local Qdrant did not start")
                ollama = Client(host=args.ollama_url, timeout=120)
                memory = open_memory(args, ollama)
                results = run(memory, ollama, Observations(128))
            finally:
                server.terminate()
                server.wait(timeout=15)
    assert not attempted, attempted
    args.output.write_text(
        json.dumps({"observer_checks": local_checks, **results}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()

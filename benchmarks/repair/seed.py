"""Seed one known extraction fault, with real model-generated embeddings."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from time import monotonic_ns

from benchmark_agent.model.client import MODEL_TIMEOUT
from benchmark_agent.profile import PROFILE, model_url
from benchmark_agent.protocol import MAX_FRAME_BYTES
from httpx import Client

from benchmarks.inputs.json_fields import items, record, text


@contextmanager
def controlled_extractions(
    models: str,
    requests: list[tuple[str, str | None]],
    calls: list[dict[str, object]],
) -> Iterator[str]:
    """Control only declared extraction replies. All embeddings and answers are real.

    Every note requires its own ordered Mem0 request and two native embeddings.
    A question may use the real inference service exactly once. Neither the
    approved answers nor the edited memory are available at this boundary.
    """
    expected: list[tuple[str, str, str | None]] = []
    for note, memory in requests:
        if memory is None:
            expected.extend([("query", note, None), ("answer", note, None)])
        else:
            expected.extend(
                [
                    ("embedding", f"user: {note} ", None),
                    ("extract", note, memory),
                    ("embedding", memory, None),
                ]
            )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            """Keep the console free of per-request traffic during the replay."""

        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_FRAME_BYTES or not expected:
                self.send_error(400)
                return
            operation, operand, stored = expected.pop(0)
            body = record(json.loads(self.rfile.read(size)))
            started = monotonic_ns()
            if operation == "extract":
                if (
                    self.path != "/v1/chat/completions"
                    or body["model"] != PROFILE["extraction"]["name"]
                    or operand
                    not in text(record(items(body["messages"])[-1])["content"])
                ):
                    self.send_error(400)
                    return
                reply = json.dumps({"memory": [{"text": stored}]})
                response = json.dumps(
                    {
                        "id": f"controlled-{len(calls)}",
                        "object": "chat.completion",
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": reply,
                                },
                                "finish_reason": "stop",
                            }
                        ],
                    }
                ).encode()
                calls.append({"operation": self.path, "provider": "seeded"})
            else:
                answer = operation == "answer"
                endpoint = "chat/completions" if answer else "embeddings"
                if (
                    self.path != f"/v1/{endpoint}"
                    or body["model"]
                    != PROFILE["answer" if answer else "embedding"]["name"]
                    or (not answer and body["input"] != [operand])
                    or (
                        answer
                        and operand
                        not in json.dumps(body["messages"], ensure_ascii=False)
                    )
                ):
                    self.send_error(400)
                    return
                submitted = datetime.now(UTC).isoformat()
                result = upstream.post(endpoint, json=body).raise_for_status()
                response = result.content
                usage = result.json()["usage"]
                calls.append(
                    {
                        "operation": self.path,
                        "provider": "llama.cpp",
                        "submitted_at": submitted,
                        "input_tokens": usage["prompt_tokens"],
                        "output_tokens": usage.get("completion_tokens", 0),
                        "elapsed_ns": monotonic_ns() - started,
                    }
                )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    planned = len(expected)
    with (
        Client(
            base_url=model_url(models), timeout=MODEL_TIMEOUT, trust_env=False
        ) as upstream,
        HTTPServer(("127.0.0.1", 0), Handler) as server,
    ):
        thread = Thread(target=server.serve_forever, args=(0.1,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()
    if expected or len(calls) != planned:
        raise ValueError(
            "The native model calls did not match the frozen operations"
        )

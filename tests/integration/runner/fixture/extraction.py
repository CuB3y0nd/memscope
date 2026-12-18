"""Seed one known extraction fault, with real model-generated embeddings."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from time import monotonic_ns

from benchmark_agent.profile import PROFILE, model_url
from benchmark_agent.protocol import MAX_FRAME_BYTES
from httpx import Client

from benchmarks.inputs.json_fields import items, record, text


@contextmanager
def seeded_extraction(
    models: str, note: str, memory: str, calls: list[dict[str, object]]
) -> Iterator[str]:
    """Serve one fixed extraction and forward exactly two native embeddings.

    This is a synthetic development control. The actual Mem0 client must
    supply the operator note, then consume the seeded reply. No task answer
    or stored state is produced here. The endpoint closes before replay.
    """
    query = f"user: {note} "
    expected = [query, None, memory]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_FRAME_BYTES or not expected:
                self.send_error(400)
                return
            operand = expected.pop(0)
            body = record(json.loads(self.rfile.read(size)))
            started = monotonic_ns()
            if operand is None:
                if (
                    self.path != "/v1/chat/completions"
                    or body["model"] != PROFILE["extraction"]["name"]
                    or note
                    not in text(record(items(body["messages"])[-1])["content"])
                ):
                    self.send_error(400)
                    return
                reply = json.dumps({"memory": [{"text": memory}]})
                response = json.dumps(
                    {
                        "id": "seeded-extraction",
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
                if (
                    self.path != "/v1/embeddings"
                    or body["model"] != PROFILE["embedding"]["name"]
                    or body["input"] != [operand]
                ):
                    self.send_error(400)
                    return
                result = upstream.post(
                    "embeddings", json=body
                ).raise_for_status()
                response = result.content
                calls.append(
                    {
                        "operation": self.path,
                        "provider": "llama.cpp",
                        "input_tokens": result.json()["usage"]["prompt_tokens"],
                        "elapsed_ns": monotonic_ns() - started,
                    }
                )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with (
        Client(
            base_url=model_url(models), timeout=120, trust_env=False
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
    if expected or len(calls) != 3:
        raise ValueError(
            "The seed did not pass through the exact native extraction"
        )

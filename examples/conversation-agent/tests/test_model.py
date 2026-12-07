"""Regression checks for the model-request evidence boundary."""

import json
import unittest
from collections.abc import Callable
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from os import environ
from threading import Thread
from types import SimpleNamespace
from typing import Never
from unittest.mock import patch

from httpx import Request
from replay.model import answer_question, request_context


class RequestContextTests(unittest.TestCase):
    """Check that only the actual, attributable request yields a fragment."""

    def test_reads_the_fragment_from_the_serialized_chat(self) -> None:
        """Recover exact quoted text from the serialized model request."""
        request = Request(
            "POST",
            "http://127.0.0.1:11434/api/chat",
            json={
                "messages": [
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"memory_context": 'Stored note — "confirmed"'}
                        ),
                    }
                ]
            },
        )
        self.assertEqual(request_context(request), 'Stored note — "confirmed"')

    def test_leaves_missing_or_unreadable_context_unknown(self) -> None:
        """Treat malformed and incomplete requests as unavailable evidence."""
        for content in (b"{", b'{"messages":[]}', b'{"messages":[{"role":"system"}]}'):
            with self.subTest(content=content):
                request = Request(
                    "POST", "http://127.0.0.1:11434/api/chat", content=content
                )
                self.assertIsNone(request_context(request))

    def test_captures_the_request_when_the_model_fails(self) -> None:
        """Preserve the outbound observation when model inference fails."""
        observed: list[str | None] = []

        def capture(fragment: str | None) -> None:
            observed.append(fragment)
            raise ValueError("observer failed")

        def model_client(
            *,
            event_hooks: dict[str, list[Callable[[Request], None]]],
            **options: object,
        ) -> SimpleNamespace:
            def chat(**body: object) -> Never:
                request = Request("POST", "http://127.0.0.1:11434/api/chat", json=body)
                event_hooks["request"][0](request)
                raise RuntimeError("model disconnected")

            return SimpleNamespace(chat=chat)

        with (
            patch.dict("sys.modules", {"ollama": SimpleNamespace(Client=model_client)}),
            self.assertRaisesRegex(RuntimeError, "model disconnected"),
        ):
            answer_question(
                "http://127.0.0.1:11434",
                "What did the note say?",
                "The task was confirmed.",
                on_context=capture,
            )
        self.assertEqual(observed, ["The task was confirmed."])

    def test_explains_the_answer_schema_in_the_actual_request(self) -> None:
        """Tell the model the same string contract the application enforces."""
        requests: list[bytes] = []

        class ModelEndpoint(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                requests.append(self.rfile.read(int(self.headers["Content-Length"])))
                response = json.dumps(
                    {"message": {"role": "assistant", "content": '{"answer":"eight"}'}}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        observed: list[str | None] = []
        # The Ollama module creates a default client when first imported.
        with (
            patch.dict(environ, {"NO_PROXY": "*", "no_proxy": "*"}),
            ThreadingHTTPServer(("127.0.0.1", 0), ModelEndpoint) as server,
        ):
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                reply = answer_question(
                    f"http://127.0.0.1:{server.server_port}",
                    "How many meals were there?",
                    "There were eight meals.",
                    on_context=observed.append,
                    question_date=date(2022, 4, 4),
                )
            finally:
                server.shutdown()
                worker.join()

        self.assertEqual(len(requests), 1)
        request = json.loads(requests[0])
        user_message = json.loads(request["messages"][-1]["content"])
        self.assertEqual(user_message["question_date"], "2022-04-04")
        self.assertEqual(user_message["question"], "How many meals were there?")
        self.assertEqual(user_message["memory_context"], "There were eight meals.")
        schema = request["format"]
        self.assertEqual(schema["properties"]["answer"]["type"], "string")
        message = request["messages"][0]
        self.assertEqual(message["role"], "system")
        schema_line = message["content"].splitlines()[-1]
        _, start, content = schema_line.partition("{")
        self.assertEqual(start, "{")
        self.assertEqual(json.loads(start + content), schema)
        self.assertEqual(observed, ["There were eight meals."])
        self.assertEqual(reply.output.answer, "eight")

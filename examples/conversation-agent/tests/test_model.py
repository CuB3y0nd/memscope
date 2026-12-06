"""Regression checks for the model-request evidence boundary."""

import json
import unittest
from collections.abc import Callable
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
                on_context=observed.append,
            )
        self.assertEqual(observed, ["The task was confirmed."])

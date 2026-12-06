"""Regression checks for the model-request evidence boundary."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from decision import decide_support, request_context
from httpx import Request


class RequestContextTests(unittest.TestCase):
    """Check that only the actual, attributable request yields a fragment."""

    def test_reads_the_fragment_from_the_serialized_chat(self) -> None:
        request = Request(
            "POST",
            "http://127.0.0.1:11434/api/chat",
            json={
                "messages": [
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"subscription_context": 'Atlas — "Basic"'}
                        ),
                    }
                ]
            },
        )
        self.assertEqual(request_context(request), 'Atlas — "Basic"')

    def test_leaves_missing_or_unreadable_context_unknown(self) -> None:
        for content in (b"{", b'{"messages":[]}', b'{"messages":[{"role":"system"}]}'):
            with self.subTest(content=content):
                request = Request(
                    "POST", "http://127.0.0.1:11434/api/chat", content=content
                )
                self.assertIsNone(request_context(request))

    def test_captures_the_request_when_the_model_fails(self) -> None:
        observed: list[str | None] = []

        def model_client(**options):
            def chat(**body):
                request = Request("POST", "http://127.0.0.1:11434/api/chat", json=body)
                options["event_hooks"]["request"][0](request)
                raise RuntimeError("model disconnected")

            return SimpleNamespace(chat=chat)

        with (
            patch.dict("sys.modules", {"ollama": SimpleNamespace(Client=model_client)}),
            self.assertRaisesRegex(RuntimeError, "model disconnected"),
        ):
            decide_support(
                "http://127.0.0.1:11434",
                "Atlas uses Basic.",
                on_context=observed.append,
            )
        self.assertEqual(observed, ["Atlas uses Basic."])

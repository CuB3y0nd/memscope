"""Regression checks for the model-request evidence boundary."""

import json
import unittest

from decision import request_context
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

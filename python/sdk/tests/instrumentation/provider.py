"""Supply deterministic responses through real OpenAI clients."""

from collections.abc import Callable

from httpx2 import Client as HttpClient
from httpx2 import MockTransport, Request, Response
from openai import OpenAI


def openai_client(base_url: str, send: Callable[[Request], Response]) -> OpenAI:
    """Use a native SDK client with a deterministic transport in local tests."""
    return OpenAI(
        base_url=base_url,
        api_key="local",
        max_retries=0,
        http_client=HttpClient(transport=MockTransport(send), trust_env=False),
    )


def model_reply(message: dict[str, object]) -> dict[str, object]:
    """Construct a complete Chat Completions response to test native parsing."""
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 0,
        "model": "test",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }

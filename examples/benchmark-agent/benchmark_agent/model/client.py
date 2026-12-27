"""Configure native OpenAI clients for the trusted local model endpoint."""

from pathlib import Path

from httpx2 import AsyncClient, AsyncHTTPTransport, Timeout
from openai import AsyncOpenAI

from benchmark_agent.profile import (
    ANSWER_TIMEOUT_SECONDS,
    LOCAL_MODEL_KEY,
    model_url,
)


def answer_client(url: str, *, socket: Path | None = None) -> AsyncOpenAI:
    """Use a fixed endpoint or the attempt's Unix socket with retries disabled."""
    timeout = Timeout(ANSWER_TIMEOUT_SECONDS, connect=5)
    return AsyncOpenAI(
        base_url=model_url(url),
        api_key=LOCAL_MODEL_KEY,
        max_retries=0,
        http_client=AsyncClient(
            transport=AsyncHTTPTransport(uds=str(socket)) if socket else None,
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
        ),
        timeout=timeout,
    )

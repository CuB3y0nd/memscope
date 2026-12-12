"""Exercise admission and accounting with a local stand-in for Ollama."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import httpx
import pytest

from runner.gateway import answer_gateway

MODEL = "reference:test"
DIGEST = "a" * 64
OPTIONS = {"num_ctx": 128, "num_predict": 8}


@contextmanager
def provider(status: int = 200) -> Iterator[tuple[int, list[bytes]]]:
    """Expose one loopback provider and retain each actual POST body."""
    posted: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def _json(self, code: int, document: dict[str, object]) -> None:
            content = json.dumps(document).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:
            """Answer only the host model identity check."""
            assert self.path == "/api/tags"
            self._json(200, {"models": [{"name": MODEL, "digest": DIGEST}]})

        def do_POST(self) -> None:
            """Record a request and return the selected provider outcome."""
            assert self.path == "/api/chat"
            assert "Authorization" not in self.headers
            posted.append(self.rfile.read(int(self.headers["Content-Length"])))
            self._json(
                status,
                {"model": MODEL, "prompt_eval_count": 10, "eval_count": 3},
            )

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port, posted
        finally:
            server.shutdown()
            thread.join()


def _request() -> dict[str, object]:
    return {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "Answer the inventory question."},
            {"role": "user", "content": "What is the label?"},
        ],
        "tools": [],
        "stream": False,
        "think": False,
        "options": OPTIONS,
    }


def test_only_sends_and_accounts_for_one_approved_request() -> None:
    """Deny out-of-profile requests before they count against the allowance."""
    with (
        provider() as (port, posted),
        answer_gateway(port, MODEL, DIGEST, OPTIONS) as (
            path,
            usage,
        ),
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(path)),
        ) as client,
    ):
        body = _request()
        assert client.post("/api/pull", json=body).status_code == 403
        assert (
            client.post(
                "/api/chat", json={**body, "model": "other"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/chat", json={**body, "options": {"num_ctx": 9999}}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/chat", json={**body, "keep_alive": -1}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/chat", json={**body, "format": {"type": "object"}}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/chat", json={**body, "tools": [{"type": "function"}]}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/chat", content=b'{"model":"x","model":"y"}'
            ).status_code
            == 400
        )
        assert not posted
        assert not usage
        assert (
            client.post(
                "/api/chat",
                json=body,
                headers={"Authorization": "not-forwarded"},
            ).status_code
            == 200
        )
        assert client.post("/api/chat", json=body).status_code == 429
    assert not path.exists()
    assert [json.loads(item) for item in posted] == [body]
    assert len(usage) == 1
    assert usage[0].provider_status == 200
    assert usage[0].input_tokens == 10
    assert usage[0].output_tokens == 3


def test_provider_failure_consumes_the_reservation() -> None:
    """Keep the failed request in usage and reject unreserved retries."""
    with (
        provider(503) as (port, posted),
        answer_gateway(port, MODEL, DIGEST, OPTIONS) as (
            path,
            usage,
        ),
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(path)),
        ) as client,
    ):
        assert client.post("/api/chat", json=_request()).status_code == 502
        assert client.post("/api/chat", json=_request()).status_code == 429
    assert not path.exists()
    assert len(posted) == len(usage) == 1
    assert usage[0].provider_status == 503
    assert usage[0].input_tokens is usage[0].output_tokens is None


def test_rejects_a_changed_provider_model() -> None:
    """Reject a digest mismatch before exposing the execution capability."""
    with (
        provider() as (port, posted),
        pytest.raises(ValueError, match="digest"),
        answer_gateway(port, MODEL, "b" * 64, OPTIONS),
    ):
        pytest.fail("Mismatched provider exposed an execution capability")
    assert not posted

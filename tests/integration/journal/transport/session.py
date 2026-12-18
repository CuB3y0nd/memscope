"""Read authorized browser responses and server-sent events from a test Workbench."""

import json
from http.client import HTTPConnection, HTTPResponse
from urllib.parse import urlsplit

from transport.http import (
    BASE_URL,
)


def browser_request(
    method: str,
    path: str,
    expected: int,
    *,
    cookie: str | None = None,
    origin: str | None = None,
    csrf: str | None = None,
    bearer: str | None = None,
    data: dict[str, object] | None = None,
) -> tuple[bytes, str | None]:
    """Read a complete loopback response and return its body and cookie header."""
    url = urlsplit(BASE_URL)
    connection = HTTPConnection(url.hostname or "", url.port, timeout=3)
    headers: dict[str, str] = {}
    if origin is not None:
        headers["Origin"] = origin
    if cookie is not None:
        headers["Cookie"] = cookie
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    if bearer is not None:
        headers["Authorization"] = f"Bearer {bearer}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    try:
        connection.request(
            method, path, None if data is None else json.dumps(data), headers
        )
        with connection.getresponse() as result:
            return _checked(result, path, expected)
    finally:
        connection.close()


def next_event(stream: HTTPResponse) -> str:
    """Read the name of one server-sent event and consume its empty payload."""
    while line := stream.readline():
        if line.startswith(b"event: "):
            name = line.removeprefix(b"event: ").strip().decode()
            assert stream.readline().strip() == b"data: {}"
            assert stream.readline().strip() == b""
            return name
    raise AssertionError("Invalidation stream closed before the next event")


def _checked(
    response: HTTPResponse, path: str, expected: int
) -> tuple[bytes, str | None]:
    """Assert exact access and disable storage of an evidence or session response."""
    assert response.status == expected, (path, expected, response.status)
    assert response.getheader("Cache-Control") == "no-store", path
    return response.read(), response.getheader("Set-Cookie")

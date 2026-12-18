"""Verify the real Workbench session, request boundaries, and logout."""

import json
from http.client import HTTPConnection, HTTPResponse
from urllib.parse import urlsplit

from fixtures.selected_checks import approval_settings
from transport.http import (
    BASE_URL,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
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


def _checked(
    response: HTTPResponse, path: str, expected: int
) -> tuple[bytes, str | None]:
    """Assert exact access and disable storage of an evidence or session response."""
    assert response.status == expected, (path, expected, response.status)
    assert response.getheader("Cache-Control") == "no-store", path
    return response.read(), response.getheader("Set-Cookie")


def main() -> None:
    """Exercise operator login, isolated capture credentials, and revocation."""
    session = "/v1/session"
    settings = "/v1/settings"
    management = "/v1/checks/sources"
    login: dict[str, object] = {"token": READ_TOKEN}
    browser_request("GET", session, 401)
    browser_request("GET", settings, 401)
    browser_request("GET", management, 401)
    browser_request("GET", management, 403, bearer=INGEST_TOKEN)
    browser_request("GET", "/v1/updates", 401)
    browser_request("POST", session, 403, data=login)
    browser_request(
        "POST", session, 403, origin="https://other.example", data=login
    )
    browser_request(
        "POST", session, 401, origin=BASE_URL, data={"token": INGEST_TOKEN}
    )
    body, cookie_header = browser_request(
        "POST", session, 200, origin=BASE_URL, data=login
    )
    assert cookie_header is not None
    cookie, *attributes = cookie_header.split("; ")
    assert {
        "HttpOnly",
        "SameSite=Strict",
        "Path=/v1",
        "Max-Age=43200",
    }.issubset(attributes)
    assert READ_TOKEN.encode() not in body
    assert READ_TOKEN not in cookie_header
    credentials = json.loads(body)
    assert set(credentials) == {"id", "csrf_token"}
    assert isinstance(credentials["id"], str)
    assert isinstance(credentials["csrf_token"], str)
    csrf = credentials["csrf_token"]
    refreshed, _ = browser_request("GET", session, 200, cookie=cookie)
    assert json.loads(refreshed) == credentials
    browser_request("GET", management, 200, cookie=cookie)
    document: dict[str, object] = {
        "approval": approval_settings("source_fidelity", SOURCE_ID),
        "subject": {
            "source_id": SOURCE_ID,
            "event_id": json.loads(FIXTURE.read_text(encoding="utf-8"))[
                "events"
            ][0]["event_id"],
        },
    }
    browser_request(
        "POST",
        "/v1/checks/preview",
        403,
        cookie=cookie,
        origin="https://other.example",
        csrf=csrf,
        data=document,
    )
    browser_request(
        "POST",
        "/v1/checks/preview",
        200,
        cookie=cookie,
        origin=BASE_URL,
        csrf=csrf,
        data=document,
    )
    configured, _ = browser_request("GET", settings, 200, cookie=cookie)
    state = json.loads(configured)
    registration = state.pop("capture_sources")
    assert isinstance(registration["backend_source_id"], str)
    assert isinstance(registration["execution_source_id"], str)
    assert state == {
        "observations": "available",
        "findings": "available",
        "checks": "available",
        "experiments": "available",
        "analyst": "unavailable",
        "apply": "unavailable",
    }
    events, _ = browser_request("GET", "/v1/events", 200, cookie=cookie)
    assert isinstance(json.loads(events)["events"], list)
    browser_request("GET", "/v1/events/page", 404, cookie=cookie)
    browser_request("GET", "/v1/memories", 404, cookie=cookie)
    browser_request("GET", "/v1/sources", 404, cookie=cookie)
    browser_request(
        "POST",
        "/v1/memories/search",
        200,
        cookie=cookie,
        origin=BASE_URL,
        data={"query": "observed text"},
    )
    browser_request(
        "GET", settings, 401, cookie=cookie, origin="https://other.example"
    )
    browser_request("GET", settings, 401, cookie=f"{cookie}; {cookie}")
    browser_request("GET", settings, 401, cookie=cookie, bearer="invalid")
    browser_request(
        "POST",
        "/v1/events",
        401,
        cookie=cookie,
        origin=BASE_URL,
        data={"schema_version": 1, "events": []},
    )
    browser_request("POST", "/mcp", 401, cookie=cookie, data={})
    browser_request("DELETE", session, 403, cookie=cookie, csrf=csrf)
    browser_request("DELETE", session, 403, cookie=cookie, origin=BASE_URL)
    _verify_stream(cookie, csrf)
    browser_request("GET", settings, 401, cookie=cookie)
    browser_request("GET", management, 401, cookie=cookie)
    browser_request("GET", session, 401, cookie=cookie)
    browser_request("GET", settings, 200, bearer=READ_TOKEN)


def next_event(stream: HTTPResponse) -> str:
    """Read the name of one server-sent event and consume its empty payload."""
    while line := stream.readline():
        if line.startswith(b"event: "):
            name = line.removeprefix(b"event: ").strip().decode()
            assert stream.readline().strip() == b"data: {}"
            assert stream.readline().strip() == b""
            return name
    raise AssertionError("Invalidation stream closed before the next event")


def _verify_stream(cookie: str, csrf: str) -> None:
    """Observe durable invalidation and immediate session-wide revocation."""
    url = urlsplit(BASE_URL)
    connection = HTTPConnection(url.hostname or "", url.port, timeout=6)
    try:
        connection.request("GET", "/v1/updates", headers={"Cookie": cookie})
        with connection.getresponse() as stream:
            assert stream.status == 200
            assert stream.getheader("Content-Type") == "text/event-stream"
            assert stream.getheader("Cache-Control") == "no-store"
            batch = json.loads(FIXTURE.read_text(encoding="utf-8"))
            browser_request(
                "POST", "/v1/events", 200, bearer=INGEST_TOKEN, data=batch
            )
            assert next_event(stream) == "changed"

            _, expired = browser_request(
                "DELETE",
                "/v1/session",
                204,
                cookie=cookie,
                origin=BASE_URL,
                csrf=csrf,
            )
            assert expired is not None and "Max-Age=0" in expired
            assert next_event(stream) == "session-ended"
            assert stream.read() == b""
    finally:
        connection.close()


if __name__ == "__main__":
    main()

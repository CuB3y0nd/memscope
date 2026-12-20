"""Verify the real Workbench session, request boundaries, and logout."""

import json
from http.client import HTTPConnection
from urllib.parse import urlsplit
from uuid import uuid4

from fixtures.selected_checks import approval_settings
from transport.http import (
    BASE_URL,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
)
from transport.session import browser_request, next_event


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
    # The same session can list checks but a POST also needs its own CSRF
    # token, even when the request only previews evidence.
    browser_request(
        "POST",
        "/v1/checks/preview",
        403,
        cookie=cookie,
        origin=BASE_URL,
        data=document,
    )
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
    decision = f"/v1/experiments/{uuid4()}/1/decision"
    edit: dict[str, object] = {"target_id": str(uuid4()), "decision": "approve"}
    browser_request(
        "POST",
        decision,
        403,
        cookie=cookie,
        origin=BASE_URL,
        csrf=csrf,
        data=edit,
    )
    browser_request("POST", decision, 403, bearer=READ_TOKEN, data=edit)
    events, _ = browser_request("GET", "/v1/events?limit=1", 200, cookie=cookie)
    first_page = json.loads(events)
    assert len(first_page["events"]) == 1
    continuation = first_page["next_cursor"]
    assert isinstance(continuation, str)
    next_page = f"/v1/events?limit=1&after={continuation}"
    second, _ = browser_request("GET", next_page, 200, cookie=cookie)
    second_page = json.loads(second)
    assert len(second_page["events"]) == 1
    assert second_page["through"] == first_page["through"]
    assert second_page["events"] != first_page["events"]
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
    revoked, _ = browser_request("GET", next_page, 401, cookie=cookie)
    assert json.loads(revoked) == {"error": "unauthorized"}
    browser_request("GET", next_page, 401, bearer="invalid")
    browser_request("GET", settings, 401, cookie=cookie)
    browser_request("GET", management, 401, cookie=cookie)
    browser_request("GET", session, 401, cookie=cookie)
    browser_request("GET", settings, 200, bearer=READ_TOKEN)

    _, replacement_header = browser_request(
        "POST", session, 200, origin=BASE_URL, data=login
    )
    assert replacement_header is not None
    replacement = replacement_header.split("; ", 1)[0]
    assert replacement != cookie
    continued, _ = browser_request("GET", next_page, 200, cookie=replacement)
    assert json.loads(continued) == second_page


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

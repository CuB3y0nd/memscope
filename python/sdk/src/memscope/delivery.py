"""Send frozen observations to the Journal HTTP API."""

import urllib.request
from collections.abc import Callable
from http.client import HTTPMessage
from typing import IO


class _FixedOrigin(urllib.request.HTTPRedirectHandler):
    """Keep a deployment-issued credential on its approved Journal origin."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> None:
        """Decline redirection without attempting the alternative destination."""
        return None


def http_delivery(base_url: str, token: str) -> Callable[[bytes], bool]:
    """Create a sender for the Collector's background delivery thread.

    Args:
        base_url: Journal HTTP origin.
        token: Ingest credential issued to the reporting source.

    Returns:
        A callable that posts the original batch bytes and reports HTTP 200
        as acknowledgement. It bypasses environment proxies and uses a
        two-second request timeout. Network and HTTP failures propagate to the
        Collector's retry loop.
    """
    opener = _journal_opener()

    def send(body: bytes) -> bool:
        request = urllib.request.Request(
            f"{base_url.rstrip('/')}/v1/events",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        with opener.open(request, timeout=2) as response:
            status: object = response.status
            return isinstance(status, int) and status == 200

    return send


def check_connection(base_url: str, source_id: str, token: str) -> bool:
    """Confirm one source grant at its configured Journal without sending evidence.

    Perform one bounded POST. Return True only after the Journal acknowledges
    this source. HTTP and network errors propagate to the background caller.
    """
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/sources/{source_id}/connection",
        method="POST",
        headers={"Authorization": f"Bearer {token}"},
    )
    with _journal_opener().open(request, timeout=2) as response:
        status: object = response.status
        return status == 204


def _journal_opener() -> urllib.request.OpenerDirector:
    """Keep source credentials on the configured origin for all SDK requests."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _FixedOrigin()
    )

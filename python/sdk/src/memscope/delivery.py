"""Send frozen observations to the Journal HTTP API."""

import urllib.request
from collections.abc import Callable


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
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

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

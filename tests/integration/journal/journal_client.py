"""HTTP client and shared observation fixtures for isolated tests."""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
INGEST_TOKEN = os.environ["MEMSCOPE_INGEST_TOKEN"]
READ_TOKEN = os.environ["MEMSCOPE_READ_TOKEN"]
SOURCE_ID = os.environ.get("MEMSCOPE_SOURCE_ID", "local")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
FIXTURE = Path(__file__).resolve().parents[2] / "contracts/observations.json"


def request(path, status=200, *, token=None, events=None, schema_version=1):
    """Make a request and require its exact HTTP status."""
    data = (
        None
        if events is None
        else json.dumps({"schema_version": schema_version, "events": events}).encode()
    )
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{BASE_URL}/v1/{path}", data=data, headers=headers)
    try:
        result = OPENER.open(req, timeout=3)
    except urllib.error.HTTPError as error:
        result = error
    with result:
        assert result.status == status, (path, status, result.status)
        return json.load(result)


def captured_version(event_id):
    """Resolve the formal version created by a recorded write."""
    event = request(f"events/{SOURCE_ID}/{event_id}", token=READ_TOKEN)
    return event["observed_version_id"]

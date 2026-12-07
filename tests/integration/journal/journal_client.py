"""HTTP client and shared observation fixtures for isolated tests."""

import copy
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE_URL = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
INGEST_TOKEN = os.environ["MEMSCOPE_INGEST_TOKEN"]
EXECUTION_TOKEN = os.environ["MEMSCOPE_EXECUTION_TOKEN"]
READ_TOKEN = os.environ["MEMSCOPE_READ_TOKEN"]
SOURCE_ID = os.environ["MEMSCOPE_SOURCE_ID"]
EXECUTION_SOURCE = os.environ["MEMSCOPE_EXECUTION_SOURCE_ID"]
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


def recall_for(context, template):
    """Create a distinct native return for the task in the context fixture."""
    recall = copy.deepcopy(template)
    recall["event_id"] = str(uuid.uuid4())
    recall["payload"]["run_id"] = context["payload"]["run_id"]
    context["payload"]["retrieval"].update(
        source_id=SOURCE_ID, event_id=recall["event_id"]
    )
    return recall

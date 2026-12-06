"""Check Journal ingestion and historical references against an empty local database."""

import copy
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE_URL = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
INGEST_TOKEN = os.environ["MEMSCOPE_INGEST_TOKEN"]
READ_TOKEN = os.environ["MEMSCOPE_READ_TOKEN"]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
FIXTURE = Path(__file__).resolve().parents[2] / "contracts/observations.json"


def request(path, status=200, *, token=None, events=None):
    """Make a request and require its exact HTTP status."""
    data = (
        None
        if events is None
        else json.dumps({"schema_version": 1, "events": events}).encode()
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


def smoke():
    """Verify authorization, idempotency, exclusive references, and atomic conflicts."""
    assert request("health") == {"status": "ok"}
    write, recall, gap = json.loads(FIXTURE.read_text())["events"]
    assert request("events", token=READ_TOKEN) == [], "Use an empty Journal database"
    request("events", 401, token=INGEST_TOKEN)
    request("events", 401, token=READ_TOKEN, events=[recall])
    request("events", 401, events=[recall])

    assert request("events", token=INGEST_TOKEN, events=[recall])[0]["position"] == "1"
    recall_path = f"events/support-demo/{recall['event_id']}"
    assert request(recall_path, token=READ_TOKEN)["recall_versions"] == [None, None]
    request(f"events/wrong-source/{recall['event_id']}", 404, token=READ_TOKEN)

    write_receipts = request("events", token=INGEST_TOKEN, events=[write, gap])
    assert [receipt["position"] for receipt in write_receipts] == ["2", "3"]
    assert request("events", token=INGEST_TOKEN, events=[write, gap]) == write_receipts
    assert request(recall_path, token=READ_TOKEN)["recall_versions"] == [
        write["event_id"],
        None,
    ]

    pro = copy.deepcopy(write)
    pro["event_id"] = str(uuid.uuid4())
    pro["payload"]["text"] = pro["payload"]["text"].replace("Basic", "Pro")
    conflict = {**pro, "event_id": write["event_id"]}
    request("events", 409, token=INGEST_TOKEN, events=[pro, conflict])
    request(f"memory-versions/{pro['event_id']}", 404, token=READ_TOKEN)
    assert request("events", token=INGEST_TOKEN, events=[pro])[0]["position"] == "4"

    version_path = f"memory-versions/{write['event_id']}"
    version = request(version_path, token=READ_TOKEN)
    assert version["text"] == write["payload"]["text"]
    assert version["captured_by"] == write["event_id"]
    assert request(recall_path, token=READ_TOKEN)["recall_versions"] == [
        write["event_id"],
        None,
    ]
    assert len(request("events", token=READ_TOKEN)) == 4
    print(
        "Journal smoke passed: authorization, late links, retries, conflicts, and old versions."
    )


if __name__ == "__main__":
    smoke()

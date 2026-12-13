"""HTTP client and shared observation fixtures for isolated tests."""

import copy
import json
import os
import urllib.error
import urllib.request
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

BASE_URL = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
CAPTURE = json.loads(Path("memscope-capture.json").read_text(encoding="utf-8"))
INGEST_TOKEN = CAPTURE["backend"]["ingest_token"]
EXECUTION_TOKEN = CAPTURE["execution"]["ingest_token"]
READ_TOKEN = os.environ["MEMSCOPE_READ_TOKEN"]
SOURCE_ID = CAPTURE["backend"]["id"]
EXECUTION_SOURCE = CAPTURE["execution"]["id"]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
FIXTURE = Path(__file__).resolve().parents[3] / "contracts/observations.json"
FIXTURE_PRODUCER = {
    "producer_id": "7c3adfa1-0ac3-438d-9e72-b196a1b41e34",
    "producer_epoch": "ed4b0fcf-f064-4cf7-a07d-8d727d617306",
}


# The authorized test endpoint may return a resource, page, or receipt array.
type WireObject = dict[str, Any]


def request(
    path: str,
    status: int = 200,
    *,
    token: str | None = None,
    origin: str = BASE_URL,
    body: WireObject | None = None,
    events: list[WireObject] | None = None,
    contents: list[WireObject] | None = None,
    gaps: list[WireObject] | None = None,
    schema_version: int = 1,
) -> Any:
    """Exercise a Journal route through the same HTTP boundary as the client.

    Args:
        path: Resource path relative to the v1 API.
        status: Exact status expected by the test.
        token: Fixture credential, or None for an unauthenticated request.
        origin: Loopback Journal origin owned by this test.
        body: Optional JSON body for a POST read.
        events: Unsequenced fixture observations for an ingest batch.
        contents: Optional manifests or chunks sent in the observation batch.
        gaps: Optional producer gap reports sent separately from observations.
        schema_version: Envelope version used for a batch.

    Returns:
        Decoded JSON response or text from an HTTP extractor rejection.
    """
    data = (
        None if body is None else json.dumps(body, ensure_ascii=False).encode()
    )
    if events is not None or contents is not None or gaps is not None:
        batch: WireObject = {
            "schema_version": schema_version,
            "events": [{**FIXTURE_PRODUCER, **event} for event in events or []],
        }
        if contents is not None:
            batch["contents"] = contents
        if gaps is not None:
            batch["gaps"] = gaps
        data = json.dumps(batch, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        f"{origin}/v1/{path}", data=data, headers=headers
    )
    try:
        result = OPENER.open(req, timeout=3)
    except urllib.error.HTTPError as error:
        result = error
    with result:
        assert result.status == status, (path, status, result.status)
        if result.headers.get_content_type() != "application/json":
            return result.read().decode()
        return json.load(result)


def submit(events: Sequence[WireObject], token: str = INGEST_TOKEN) -> Any:
    """Append fixture observations through a registered ingest source."""
    return request("events", token=token, events=list(events))


def captured_version(event_id: str) -> str:
    """Resolve the formal version created by a recorded write."""
    event = request(f"events/{SOURCE_ID}/{event_id}", token=READ_TOKEN)
    version_id = event["observed_version_id"]
    assert isinstance(version_id, str)
    return version_id


def recall_for(context: WireObject, template: WireObject) -> WireObject:
    """Create a distinct native return for the task in the context fixture."""
    recall = copy.deepcopy(template)
    recall["event_id"] = str(uuid.uuid4())
    recall["operation_id"] = str(uuid.uuid4())
    recall["run_id"] = context["run_id"]
    context["payload"]["memories"][0]["sources"][0].update(
        source_id=SOURCE_ID, event_id=recall["event_id"]
    )
    return recall


def context_payload(
    text: str | None = None, origin: WireObject | None = None
) -> WireObject:
    """Build an invocation fixture with optional explicit recall provenance."""
    return {
        "kind": "context_use",
        "invocation_id": str(uuid.uuid4()),
        "request": {"status": "not_captured"},
        "response": {"status": "not_captured"},
        "memories": (
            [
                {
                    "injected": {"status": "available", "text": text},
                    "sources": [origin] if origin is not None else [],
                }
            ]
            if text is not None
            else []
        ),
        "mapping_coverage": "partial" if origin is not None else "unknown",
    }

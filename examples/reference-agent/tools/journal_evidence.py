"""Read replay evidence from the authenticated loopback Journal."""

import json
import os
import urllib.request
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

type ReadResource = Callable[[str], dict[str, Any]]


def replay_sources(registration: Path) -> tuple[str, str]:
    """Read the backend and execution IDs from the launcher's registration."""
    capture = json.loads(registration.read_text(encoding="utf-8"))
    return capture["backend"]["id"], capture["execution"]["id"]


def journal_reader(port: int, token: str) -> ReadResource:
    """Create a reader for this Journal using the per-replay grant."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path: str) -> dict[str, Any]:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/{path}",
            headers={"Authorization": f"Bearer {token}"},
        )
        with opener.open(request, timeout=3) as response:
            payload: object = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError(f"Expected a JSON object from {path}")
        return payload

    return get


def optional_run(get: ReadResource, path: str) -> dict[str, Any] | None:
    """Read a Run if it arrived while preserving other read errors."""
    try:
        return get(path)
    except HTTPError as error:
        if error.code != HTTPStatus.NOT_FOUND:
            raise
        error.close()
        return None


def read_content(
    get: ReadResource, source: str, identity: str, summary: dict[str, Any]
) -> dict[str, str]:
    """Read authorized content at the exact source, event and field positions."""
    path = f"events/{quote(source, safe='')}/{quote(identity, safe='')}"
    field = quote(summary["field"], safe="")
    parts: list[str] = []
    for index in range(summary["chunks"]):
        try:
            part = get(f"{path}/content/{field}/{index}")
        except HTTPError as error:
            if error.code != HTTPStatus.NOT_FOUND:
                raise
            error.close()
            break
        if part["index"] != index or not isinstance(part["text"], str):
            raise ValueError(
                "Journal content chunk did not match its field and position"
            )
        parts.append(part["text"])
    body = "".join(parts)
    if summary["status"] == "available" and len(parts) == summary["chunks"]:
        if len(body.encode()) != int(summary["byte_length"]):
            raise ValueError("Journal content does not match its declared size")
        return {"status": "available", "text": body}
    if parts:
        return {"status": "truncated", "text": body}
    return {"status": "unavailable"}


def _save_content(get: ReadResource, event: dict[str, Any]) -> None:
    """Export authorized evidence alongside its original unchanged observation."""
    source = event["source_id"]
    identity = event["observation"]["event_id"]
    path = f"events/{quote(source, safe='')}/{quote(identity, safe='')}"
    attachment = {
        summary["field"]: read_content(get, source, identity, summary)
        for summary in get(path).get("contents", [])
    }
    if attachment:
        event["content_evidence"] = attachment


def save_journal(
    get: ReadResource,
    backend: str,
    execution: str,
    run_id: str | None,
    output: Path,
) -> dict[str, Any] | None:
    """Save one fixed boundary under the replay's registered sources.

    Raises:
        ValueError: A page or Run belongs to another evidence boundary.
        FileExistsError: The destination already holds local evidence.
    """
    query = {"include_runs": "true", "limit": "100"}
    page = get(f"events?{urlencode(query)}")
    through = page["through"]
    events = page["events"]
    while page["next_cursor"] is not None:
        query["after"] = page["next_cursor"]
        page = get(f"events?{urlencode(query)}")
        if page["through"] != through:
            raise ValueError("Journal pages do not share a fixed boundary")
        events.extend(page["events"])
    run = (
        optional_run(
            get,
            f"runs/{quote(execution, safe='')}/{quote(run_id, safe='')}?"
            + urlencode({"through": through}),
        )
        if run_id is not None
        else None
    )
    if any(
        event["source_id"] not in (backend, execution) for event in events
    ) or (run is not None and run["source_id"] != execution):
        raise ValueError(
            "Journal evidence does not belong to the replay's registered sources"
        )
    coverage = {}
    for source in (backend, execution):
        path = f"sources/{quote(source, safe='')}/coverage?{urlencode({'through': through})}"
        page = get(path)
        if (page["source_id"], page["through"]) != (source, through):
            raise ValueError(
                "Capture coverage does not match the Journal export boundary"
            )
        coverage[source] = page
    for event in events:
        if event.get("has_content") is True:
            _save_content(get, event)

    with NamedTemporaryFile(
        mode="w", dir=output.parent, encoding="utf-8"
    ) as file:
        json.dump(
            {
                "events": events,
                "through": through,
                "run": run,
                "capture_coverage": coverage,
            },
            file,
            indent=2,
        )
        file.write("\n")
        file.flush()
        os.link(file.name, output)
    return run

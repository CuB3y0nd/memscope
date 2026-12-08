"""Exercise the verifier's local evidence output through its command line."""

import json
import runpy
import sys
import urllib.request
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest

VERIFIER = Path(__file__).resolve().parents[1] / "tools" / "verify_trace.py"


@pytest.mark.parametrize("has_run", [True, False])
def test_journal_output_keeps_all_pages_when_context_is_unverified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    has_run: bool,
) -> None:
    """Keep recorded events even if the selected memory cannot be verified."""
    trace = tmp_path / "trace.json"
    trace.write_text(
        json.dumps(
            {
                "backend_source_id": "memory",
                "execution_source_id": "execution",
                "run_id": "task",
                "journal_delivery_confirmed": True,
                "context_use": None,
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "journal.json"
    newest = {"source_id": "execution", "position": "8"}
    oldest = {"source_id": "memory", "position": "3"}
    run = (
        {"source_id": "execution", "run_id": "task", "context": None}
        if has_run
        else None
    )
    responses = {
        "/v1/runs/execution/task": run,
        "/v1/events/page?include_runs=true&limit=100": {
            "through": "8",
            "events": [newest],
            "next_cursor": "opaque+/=",
        },
        "/v1/events/page?include_runs=true&limit=100&after=opaque%2B%2F%3D": {
            "through": "8",
            "events": [oldest],
            "next_cursor": None,
        },
    }

    class Journal:
        def open(
            self, request: urllib.request.Request, *, timeout: int
        ) -> BytesIO:
            assert (
                request.get_header("Authorization") == "Bearer test-read-token"
            )
            response = responses[request.selector]
            if response is None:
                raise HTTPError(
                    request.full_url, 404, "Not Found", Message(), None
                )
            return BytesIO(json.dumps(response).encode())

    monkeypatch.setenv("MEMSCOPE_READ_TOKEN", "test-read-token")
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Journal())
    monkeypatch.setattr(
        sys,
        "argv",
        [str(VERIFIER), str(trace), "--journal-output", str(output)],
    )

    if has_run:
        with pytest.raises(SystemExit, match="model request did not verify"):
            runpy.run_path(str(VERIFIER), run_name="__main__")
    else:
        with pytest.raises(
            SystemExit, match="no context or result for the replay"
        ):
            runpy.run_path(str(VERIFIER), run_name="__main__")

    assert json.loads(output.read_text(encoding="utf-8")) == {
        "through": "8",
        "events": [newest, oldest],
        "run": run,
    }

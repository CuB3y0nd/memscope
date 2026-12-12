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

VERIFIER = Path(__file__).resolve().parents[2] / "tools" / "verify_trace.py"
EXPORTER = VERIFIER.with_name("export_journal.py")


@pytest.mark.parametrize(
    ("command", "has_run", "trace_status"),
    [
        (VERIFIER, True, "complete"),
        (VERIFIER, False, "complete"),
        (EXPORTER, True, "complete"),
        (EXPORTER, False, "missing"),
        (EXPORTER, False, "truncated"),
    ],
)
def test_journal_output_keeps_all_pages_when_context_is_unverified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: Path,
    has_run: bool,
    trace_status: str,
) -> None:
    """Keep recorded events even if the selected memory cannot be verified."""
    trace = tmp_path / "trace.json"
    if trace_status == "complete":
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
    elif trace_status == "truncated":
        trace.write_text('{"backend_source_id":', encoding="utf-8")
    output = tmp_path / "journal.json"
    newest = {"source_id": "execution", "position": "8"}
    oldest = {"source_id": "memory", "position": "3"}
    run = (
        {"source_id": "execution", "run_id": "task", "contexts": []}
        if has_run
        else None
    )
    coverage: dict[str, dict[str, object]] = {
        source: {
            "source_id": source,
            "through": "8",
            "status": "unknown",
            "gaps": [],
            "truncated": False,
        }
        for source in ("memory", "execution")
    }
    responses = {
        "/v1/runs/execution/task?through=8": run,
        **{
            f"/v1/sources/{source}/coverage?through=8": report
            for source, report in coverage.items()
        },
        "/v1/events?include_runs=true&limit=100": {
            "through": "8",
            "events": [newest],
            "next_cursor": "opaque+/=",
        },
        "/v1/events?include_runs=true&limit=100&after=opaque%2B%2F%3D": {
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
            if trace_status != "complete":
                assert not request.selector.startswith("/v1/runs/")
            response = responses[request.selector]
            if response is None:
                raise HTTPError(
                    request.full_url, 404, "Not Found", Message(), None
                )
            return BytesIO(json.dumps(response).encode())

    monkeypatch.syspath_prepend(str(command.parent))
    monkeypatch.setenv("MEMSCOPE_READ_TOKEN", "test-read-token")
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Journal())

    if command == EXPORTER:
        registration = tmp_path / "registration.json"
        registration.write_text(
            '{"backend": {"id": "memory"}, "execution": {"id": "execution"}}',
            encoding="utf-8",
        )
        monkeypatch.setattr(
            sys,
            "argv",
            [
                str(command),
                str(registration),
                str(trace),
                str(output),
                "--port",
                "5700",
            ],
        )
        runpy.run_path(str(command), run_name="__main__")
    else:
        monkeypatch.setattr(
            sys,
            "argv",
            [str(command), str(trace), "--journal-output", str(output)],
        )
        message = (
            "model request did not verify"
            if has_run
            else "no context or result for the replay"
        )
        with pytest.raises(SystemExit, match=message):
            runpy.run_path(str(command), run_name="__main__")

    assert json.loads(output.read_text(encoding="utf-8")) == {
        "through": "8",
        "events": [newest, oldest],
        "run": run,
        "capture_coverage": coverage,
    }

"""Exercise the trusted historical-input assembly at actual date boundaries."""

import json
from pathlib import Path

from benchmarks.application import requests


def test_original_midnight_keeps_two_ordered_native_batches(
    tmp_path: Path,
) -> None:
    """Retain source precision and a shared native session across midnight."""
    workload = tmp_path / "input.json"
    source: list[dict[str, str | None]] = [
        {
            "original_role": "user",
            "content": "I will leave tomorrow.",
            "original_time": "2025-04-20T23:59:59-04:00",
            "speaker": "Traveler",
            "message_id": "first",
            "source_locator": "private/first",
        },
        {
            "original_role": "assistant",
            "content": "Your trip starts today.",
            "original_time": "2025-04-21T00:00:01-04:00",
            "speaker": None,
            "message_id": "second",
            "source_locator": "private/second",
        },
    ]
    workload.write_text(
        json.dumps(
            {
                "history": {
                    "dataset": {
                        "name": "fixture",
                        "revision": "1",
                        "variant": "fixture",
                        "digest": "not-a-runtime-field",
                    },
                    "history_id": "history",
                    "sessions": [
                        {
                            "session_id": "session",
                            "original_time": "2025-04-20T23:59:59-04:00",
                            "messages": source,
                        },
                    ],
                },
                "task": {
                    "task_id": "question",
                    "history_id": "history",
                    "question": "When will the trip start?",
                    "original_time": None,
                    "session_count": 1,
                },
            }
        ),
        encoding="utf-8",
    )
    first, second, task = requests(workload)
    assert (
        len({first["request_id"], second["request_id"], task["request_id"]})
        == 3
    )
    assert first["operation"] == second["operation"] == "ingest"
    assert first["session_id"] == second["session_id"] == "session"
    assert first["reference_date"] == "2025-04-20"
    assert second["reference_date"] == "2025-04-21"
    assert first["messages"] == [
        {
            "role": "user",
            "content": source[0]["content"],
            "original_time": source[0]["original_time"],
            "speaker": "Traveler",
        }
    ]
    assert second["messages"] == [
        {
            "role": "assistant",
            "content": source[1]["content"],
            "original_time": source[1]["original_time"],
        }
    ]
    assert task["operation"] == "task"
    assert task["session_id"] != "session"
    assert "reference_date" not in task
    assert "private/" not in json.dumps([first, second, task])

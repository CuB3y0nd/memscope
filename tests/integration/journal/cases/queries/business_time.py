"""Verify the exact basis of business time on an authorized task."""

import json
import uuid

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
    submit,
)
from transport.mcp import read_run


def task_start(
    values: dict[str, str], fields: dict[str, str], body: str
) -> WireObject:
    """Create a task entry that cites exact fields in submitted input bytes."""
    event_id = str(uuid.uuid4())
    return {
        "run_id": str(uuid.uuid4()),
        "event_id": event_id,
        "session_id": None,
        "request_context": {
            "business_time": {
                **values,
                "basis": {
                    "source_id": EXECUTION_SOURCE,
                    "event_id": event_id,
                    "fields": fields,
                },
            }
        },
        "payload": {
            "kind": "task_started",
            "input": {"status": "available", "text": body},
        },
    }


def verify_timezones() -> None:
    """Preserve the original date, DST-sensitive zone, and instant precision."""
    run_id = "73cd9a25-9454-495f-a5c7-e500bb5f6807"
    date = "2024-03-10"
    instant = "2024-03-11T03:30:00.123456789Z"
    start = task_start(
        {"date": date, "instant": instant, "timezone": "America/New_York"},
        {
            "date": "/calendar/0/as_of",
            "instant": "/calendar/0/clock",
            "timezone": "/calendar/0/zone",
        },
        json.dumps(
            {
                "calendar": [
                    {
                        "as_of": date,
                        "clock": instant,
                        "zone": "America/New_York",
                    }
                ]
            }
        ),
    )
    start["run_id"] = run_id
    request("events", 401, token=INGEST_TOKEN, events=[start])
    [received] = submit([start], EXECUTION_TOKEN)
    run_path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    request(run_path, 401, token=EXECUTION_TOKEN)
    request(
        f"{run_path}?through={int(received['position']) - 1}",
        404,
        token=READ_TOKEN,
    )
    http, mcp = read_run(run_id, received["position"])
    assert http["start"]["input"] == start["payload"]["input"]
    assert (
        http["start"]["business_time"]
        == mcp["business_time"]
        == start["request_context"]["business_time"]
    )

    offset = task_start(
        {"date": date, "instant": "2024-03-10T23:30:00-04:00"},
        {"date": "/0", "instant": "/1"},
        '["2024-03-10","2024-03-10T23:30:00-04:00"]',
    )
    submit([offset], EXECUTION_TOKEN)
    http, mcp = read_run(offset["run_id"])
    assert (
        http["start"]["business_time"]
        == mcp["business_time"]
        == offset["request_context"]["business_time"]
    )

    numeric = task_start(
        {"date": date, "instant": instant, "timezone": "-04:00"},
        {"date": "/day", "instant": "/clock", "timezone": "/zone"},
        json.dumps({"day": date, "clock": instant, "zone": "-04:00"}),
    )
    submit([numeric], EXECUTION_TOKEN)
    http, mcp = read_run(numeric["run_id"])
    assert (
        http["start"]["business_time"]
        == mcp["business_time"]
        == numeric["request_context"]["business_time"]
    )

    maximum = task_start(
        {"instant": "9999-12-31T23:59:59Z"},
        {"instant": "/clock"},
        '{"clock":"9999-12-31T23:59:59Z"}',
    )
    submit([maximum], EXECUTION_TOKEN)
    http, mcp = read_run(maximum["run_id"])
    assert (
        http["start"]["business_time"]
        == mcp["business_time"]
        == maximum["request_context"]["business_time"]
    )


def verify_unresolved_inputs() -> None:
    """Keep observations whose values cannot be verified at either read seam."""
    case_date = {"date": "2024-03-10"}
    path_date = {"date": "/day"}
    missing = task_start(case_date, path_date, '{"elsewhere":"2024-03-10"}')
    differs = task_start(case_date, path_date, '{"day":"2024-03-11"}')
    ambiguous = task_start(
        case_date, path_date, '{"day":"2024-03-11","day":"2024-03-10"}'
    )
    non_text = task_start(case_date, path_date, '{"day":["2024-03-10"]}')
    not_json = task_start(case_date, path_date, "2024-03-10")
    noncanonical = task_start(case_date, {"date": "/00"}, '["2024-03-10"]')
    declined = task_start(case_date, path_date, '{"day":"2024-03-10"}')
    declined["payload"]["input"] = {"status": "not_captured"}
    truncated = task_start(case_date, path_date, '{"day":"2024-03-10"}')
    truncated["payload"]["input"]["status"] = "truncated"
    distant = task_start(case_date, path_date, '{"day":"2024-03-10"}')
    later = task_start(case_date, path_date, '{"day":"2024-03-10"}')
    distant["request_context"]["business_time"]["basis"]["event_id"] = later[
        "event_id"
    ]
    wrong_source = task_start(case_date, path_date, '{"day":"2024-03-10"}')
    wrong_source["request_context"]["business_time"]["basis"]["source_id"] = (
        "unauthorized-source"
    )
    conflicting = task_start(
        {"date": "2024-03-11", "instant": "2024-03-10T23:30:00-04:00"},
        {"date": "/day", "instant": "/clock"},
        '{"day":"2024-03-11","clock":"2024-03-10T23:30:00-04:00"}',
    )
    unknown_zone = task_start(
        {"date": "2024-03-10", "timezone": "Unknown/Zone"},
        {"date": "/day", "timezone": "/zone"},
        '{"day":"2024-03-10","zone":"Unknown/Zone"}',
    )
    unknown_offset = task_start(
        {"date": "2024-03-10", "instant": "2024-03-10T23:30:00-00:00"},
        {"date": "/day", "instant": "/clock"},
        '{"day":"2024-03-10","clock":"2024-03-10T23:30:00-00:00"}',
    )
    sentinel_zone = task_start(
        {"date": "2024-03-10", "timezone": "Etc/Unknown"},
        {"date": "/day", "timezone": "/zone"},
        '{"day":"2024-03-10","zone":"Etc/Unknown"}',
    )
    cases = [
        missing,
        differs,
        ambiguous,
        non_text,
        not_json,
        noncanonical,
        declined,
        truncated,
        distant,
        wrong_source,
        conflicting,
        unknown_zone,
        unknown_offset,
        sentinel_zone,
    ]
    submit(cases, EXECUTION_TOKEN)
    for observation in cases:
        http, mcp = read_run(observation["run_id"])
        assert "business_time" not in http["start"]
        assert "business_time" not in mcp
        original = request(
            f"events/{EXECUTION_SOURCE}/{observation['event_id']}",
            token=READ_TOKEN,
        )
        assert (
            original["observation"]["request_context"]
            == observation["request_context"]
        )

    submit([later], EXECUTION_TOKEN)
    http, mcp = read_run(distant["run_id"])
    assert "business_time" not in http["start"] and "business_time" not in mcp


def reject_malformed_claims() -> None:
    """Reject a malformed mapping without persisting the event or time."""
    for fields in (
        {},
        {"date": ""},
        {"date": "#/day"},
        {"date": "/~2day"},
        {"date": "/day~"},
        {"date": "/day\0"},
        {"date": "/day", "instant": "/clock"},
        {"date": "/" + "é" * 128},
        {"date": "/a" * 9},
    ):
        start = task_start(
            {"date": "2024-03-10"}, fields, '{"day":"2024-03-10"}'
        )
        request("events", 400, token=EXECUTION_TOKEN, events=[start])
        request(
            f"runs/{EXECUTION_SOURCE}/{start['run_id']}", 404, token=READ_TOKEN
        )

    null_pointer = task_start(
        {"date": "2024-03-10"}, {"date": "/day"}, '{"day":"2024-03-10"}'
    )
    null_pointer["request_context"]["business_time"]["basis"]["fields"][
        "timezone"
    ] = None
    request("events", 422, token=EXECUTION_TOKEN, events=[null_pointer])


if __name__ == "__main__":
    verify_timezones()
    verify_unresolved_inputs()
    reject_malformed_claims()
    print(
        "Business Time passed: exact authorized input, timezones, and unresolved evidence."
    )

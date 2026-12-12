"""Verify task reference time against the exact authorized entry."""

import json
from typing import cast

import pytest
from memscope import BusinessTime, MemScope


@pytest.mark.parametrize(
    ("request_input", "pointers", "values"),
    [
        (
            {"reference_date": "2024-02-29", "question": "What is today?"},
            {"date": "/reference_date"},
            {"date": "2024-02-29"},
        ),
        (
            {
                "clock": {
                    "asOf": "2024-03-01T03:02:01.123456789+05:30",
                    "zone": "Asia/Kolkata",
                },
                "reference_date": "1900-01-01",
            },
            {"instant": "/clock/asOf", "timezone": "/clock/zone"},
            {
                "instant": "2024-03-01T03:02:01.123456789+05:30",
                "timezone": "Asia/Kolkata",
            },
        ),
        (
            {"a/b~1": [{"": "2024-02-29"}]},
            {"date": "/a~1b~01/0/"},
            {"date": "2024-02-29"},
        ),
    ],
    ids=[
        "calendar date",
        "nested precise instant and timezone",
        "escaped path",
    ],
)
def test_time_cites_the_task_entry_without_changing_the_call(
    recorded: tuple[MemScope, list[dict[str, object]]],
    request_input: dict[str, object],
    pointers: dict[str, str],
    values: dict[str, str],
) -> None:
    """Read independently shaped inputs and preserve the native call and result."""
    sdk, events = recorded
    original = request_input.copy()
    original_return = object()
    calls: list[dict[str, object]] = []

    @sdk.task(
        input=lambda request: request,
        session_id="actual-session",
        business_time=BusinessTime.from_task_input(**pointers),
    )
    def handle(request: dict[str, object]) -> object:
        assert request is request_input
        calls.append(request)
        request.clear()
        return original_return

    assert handle(request_input) is original_return
    assert len(calls) == 1
    sdk.finish()
    start, result = events
    payload = cast("dict[str, object]", start["payload"])
    captured = cast("dict[str, str]", payload["input"])
    assert json.loads(captured["text"]) == original
    assert start["request_context"] == {
        "business_time": {
            **values,
            "basis": {
                "source_id": "execution",
                "event_id": start["event_id"],
                "fields": pointers,
            },
        }
    }
    assert "request_context" not in result


@pytest.mark.parametrize(
    ("request_input", "pointers", "status"),
    [
        (
            {"date": "2024-02-29", "extra": "x" * 4096},
            {"date": "/date"},
            "truncated",
        ),
        (
            {"date": "2024-02-29", "extra": object()},
            {"date": "/date"},
            "unavailable",
        ),
        ('{"date":"2024-02-29"}', {"date": "/date"}, "available"),
        ({"date": "2024-02-29"}, {"date": "/missing"}, "available"),
        ({"date": "2024-02-29"}, {"date": "date"}, "available"),
        ({"date": "2024-02-29"}, {"date": ""}, "available"),
        ({"a~2": "2024-02-29"}, {"date": "/a~2"}, "available"),
        ({"界" * 86: "2024-02-29"}, {"date": "/" + "界" * 86}, "available"),
        (
            {"a": [[[[[[[["2024-02-29"]]]]]]]]},
            {"date": "/a" + "/0" * 8},
            "available",
        ),
        ({"dates": ["2024-02-29"]}, {"date": "/dates/00"}, "available"),
        ({"dates": ["2024-02-29"]}, {"date": "/dates/1"}, "available"),
        ({"date": "2024-02-30"}, {"date": "/date"}, "available"),
        ({"date": 20240229}, {"date": "/date"}, "available"),
        ({"time": "2024-02-29T12:34:56"}, {"instant": "/time"}, "available"),
        ({"zone": "UTC"}, {"timezone": "/zone"}, "available"),
        (
            {"d": "2024-02-29", "tz": ""},
            {"date": "/d", "timezone": "/tz"},
            "available",
        ),
        (
            {"d": "2024-02-29", "tz": "UTC\n"},
            {"date": "/d", "timezone": "/tz"},
            "available",
        ),
        (
            {"d": "2024-02-29", "tz": "UTC\x7f"},
            {"date": "/d", "timezone": "/tz"},
            "available",
        ),
    ],
    ids=[
        "truncated",
        "unavailable",
        "opaque text",
        "missing key",
        "unrooted path",
        "root document",
        "invalid escape",
        "utf8 path limit",
        "path depth limit",
        "noncanonical array index",
        "absent array element",
        "invalid date",
        "unexpected value type",
        "instant without offset",
        "timezone alone",
        "invalid optional timezone",
        "newline in timezone",
        "DEL character in timezone",
    ],
)
def test_incomplete_time_evidence_leaves_the_task_start_available(
    recorded: tuple[MemScope, list[dict[str, object]]],
    request_input: object,
    pointers: dict[str, str],
    status: str,
) -> None:
    """Omit unproven reference time without losing the real task or its failure."""
    sdk, events = recorded
    original = RuntimeError("original application failure")
    with (
        pytest.raises(RuntimeError) as raised,
        sdk.task(
            input=request_input,
            business_time=BusinessTime.from_task_input(**pointers),
        ),
    ):
        raise original
    assert raised.value is original
    sdk.finish()
    start, result = events
    payload = cast("dict[str, dict[str, str]]", start["payload"])
    assert payload["input"]["status"] == status
    assert "request_context" not in start
    assert result["payload"] == {
        "kind": "task_result",
        "outcome": "failed",
        "output": None,
    }


@pytest.mark.parametrize("capture_input", [False])
def test_disabled_input_capture_cannot_leak_reference_time(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Honor the capture decision even if the caller labels a valid input field."""
    sdk, events = recorded
    with sdk.task(
        input={"date": "2024-02-29"},
        business_time=BusinessTime.from_task_input(date="/date"),
    ):
        pass
    sdk.finish()
    assert events[0]["payload"] == {
        "kind": "task_started",
        "input": {"status": "not_captured"},
    }
    assert "request_context" not in events[0]

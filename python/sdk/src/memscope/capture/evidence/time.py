"""Identify the reference time used at the existing task input boundary."""

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import cast

from memscope.capture.evidence.fields import bounded_text, native_timestamp

_MAX_POINTER_BYTES = 256
_MAX_POINTER_COMPONENTS = 8


def _resolve_text(document: object, pointer: str) -> str | None:
    """Resolve a bounded RFC 6901 path to a string in captured JSON."""
    if not bounded_text(pointer, _MAX_POINTER_BYTES) or not pointer.startswith(
        "/"
    ):
        return None
    components = pointer[1:].split("/")
    if len(components) > _MAX_POINTER_COMPONENTS:
        return None
    value = document
    for component in components:
        if re.search(r"~(?![01])", component):
            return None
        key = component.replace("~1", "/").replace("~0", "~")
        if type(value) is dict:
            value = cast("dict[str, object]", value).get(key)
        elif type(value) is list and re.fullmatch(r"0|[1-9][0-9]*", key):
            items = cast("list[object]", value)
            index = int(key)
            if index >= len(items):
                return None
            value = items[index]
        else:
            return None
    return value if type(value) is str else None


def _calendar_date(value: str) -> bool:
    """Validate calendar precision while preserving the exact input spelling."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _time_zone_text(value: str) -> bool:
    """Match the Journal's wire bounds for a timezone name or offset."""
    return bounded_text(value, 64) and not re.search(
        r"[\x00-\x1f\x7f-\x9f]", value
    )


@dataclass(frozen=True, slots=True)
class BusinessTime:
    """Locations of reference values the application actually uses.

    Build a selection with `from_task_input` and pass it to `sdk.task`.
    Selecting evidence never changes the values supplied to the application.
    """

    date: str | None = None
    instant: str | None = None
    timezone: str | None = None

    @classmethod
    def from_task_input(
        cls,
        *,
        date: str | None = None,
        instant: str | None = None,
        timezone: str | None = None,
    ) -> BusinessTime:
        """Select reference values from the same task's captured JSON input.

        Args:
            date: JSON Pointer to the calendar date actually used (`YYYY-MM-DD`).
            instant: JSON Pointer to the precise timestamp actually used (with
                its explicit UTC offset).
            timezone: JSON Pointer to an explicitly supplied time zone, when
                the application uses one.

        Returns:
            A selection to use alongside the task's materialized input. Supply
            a date, an instant, or both. If any selected value is unavailable
            in the complete authorized input, the SDK omits the time evidence.
        """
        return cls(date=date, instant=instant, timezone=timezone)

    def _evidence(
        self, input_text: str, source: str, start_event: str
    ) -> dict[str, object] | None:
        """Read values from the frozen entry and bind them to their exact paths."""
        if self.date is None and self.instant is None:
            return None
        try:
            input_value: object = json.loads(input_text)
        except ValueError, RecursionError:
            return None

        values: dict[str, object] = {}
        fields: dict[str, str] = {}
        selections = (
            ("date", self.date, _calendar_date),
            ("instant", self.instant, native_timestamp),
            ("timezone", self.timezone, _time_zone_text),
        )
        for name, pointer, accepts in selections:
            if pointer is None:
                continue
            value = _resolve_text(input_value, pointer)
            if value is None or not accepts(value):
                return None
            values[name] = value
            fields[name] = pointer
        return {
            **values,
            "basis": {
                "source_id": source,
                "event_id": start_event,
                "fields": fields,
            },
        }

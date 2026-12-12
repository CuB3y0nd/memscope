"""Reference time an application actually used in normal execution."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal, TypedDict

from memscope.capture.evidence.fields import (
    bounded_text,
    event_id,
    native_timestamp,
)


class TimeBasis(TypedDict):
    """An immutable evidence reference for the submitted business time."""

    source_id: str
    event_id: str


@dataclass(frozen=True, slots=True)
class BusinessTime:
    """Actual date or instant supplied to the application by a known input.

    Use `basis="task_input"` when the task's authorized materialized input
    contains the same `reference_date`, `reference_instant`, and
    `reference_timezone` fields that the task uses. Other applications can
    cite existing authorized evidence through a source and event reference.
    """

    basis: TimeBasis | Literal["task_input"]
    date: str | None = None
    instant: str | None = None
    timezone: str | None = None

    def fields(
        self, input_value: object, source: str, start_event: str
    ) -> dict[str, object] | None:
        """Freeze valid fields and the original evidence they cite."""
        if self.date is None and self.instant is None:
            return None
        if self.date is not None:
            if type(self.date) is not str or not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}", self.date
            ):
                return None
            try:
                date.fromisoformat(self.date)
            except ValueError:
                return None
        if self.instant is not None and native_timestamp(self.instant) is None:
            return None
        if self.timezone is not None and not bounded_text(self.timezone, 64):
            return None
        fields = {
            key: value
            for key, value in (
                ("date", self.date),
                ("instant", self.instant),
                ("timezone", self.timezone),
            )
            if value is not None
        }
        if type(self.basis) is str and self.basis == "task_input":
            if type(input_value) is not dict or any(
                type(input_value.get(f"reference_{key}")) is not str
                or input_value[f"reference_{key}"] != value
                for key, value in fields.items()
            ):
                return None
            return {
                **fields,
                "basis": {"source_id": source, "event_id": start_event},
            }
        if type(self.basis) is not dict or not (
            bounded_text(self.basis.get("source_id"), 128)
            and event_id(self.basis.get("event_id"))
        ):
            return None
        return {
            **fields,
            "basis": {
                "source_id": self.basis["source_id"],
                "event_id": self.basis["event_id"],
            },
        }

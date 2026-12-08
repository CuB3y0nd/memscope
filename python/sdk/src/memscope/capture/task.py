"""Keep entry, request, and result capture associated with one task."""

import re
import uuid
from dataclasses import dataclass, field
from typing import Literal

from memscope.capture.collector import Collector
from memscope.capture.evidence import RecallSlot, capture_text
from memscope.capture.fields import bounded_text
from memscope.capture.fields import event_id as valid_event_id

_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")

type TaskOutcome = Literal["completed", "failed", "cancelled"]


def _recall_slot(origin: RecallSlot | None) -> RecallSlot | None:
    if type(origin) is not dict:
        return None
    source_id = origin.get("source_id")
    event_id = origin.get("event_id")
    position = origin.get("position")
    native_id = origin.get("native_id")
    if (
        type(source_id) is not str
        or len(source_id) > 128
        or not _SOURCE_ID.fullmatch(source_id)
        or event_id is None
        or not valid_event_id(event_id)
        or type(position) is not int
        or not 0 <= position < 20
        or native_id is None
        or not bounded_text(native_id, 128)
    ):
        return None
    return {
        "source_id": source_id,
        "event_id": event_id,
        "position": position,
        "native_id": native_id,
    }


@dataclass(frozen=True)
class TaskCapture:
    """Bind capture for a single invocation at the application's task entry."""

    collector: Collector
    session_id: str
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()), init=False)

    def record_start(self, input_text: str | None) -> str | None:
        """Queue authorized task input at entry.

        Args:
            input_text: Materialized input, or None to omit its text. Text over
                the 4096-byte UTF-8 limit is omitted in full.

        Returns:
            The queued event ID, or None if capture could not enqueue it.
        """
        captured = capture_text(input_text if type(input_text) is str else None)
        if input_text is None or captured["status"] == "truncated":
            captured = {"status": "not_captured"}
        return self.collector.offer(
            {"kind": "task_started", "run_id": self.run_id, "input": captured},
            self.session_id,
        )

    def record_context(
        self, fragment: str | None, *, origin: RecallSlot | None = None
    ) -> str | None:
        """Record a submitted fragment with its explicitly mapped slot, if known."""
        return self.collector.offer(
            {
                "kind": "context_use",
                "run_id": self.run_id,
                "fragment": fragment,
                "retrieval": _recall_slot(origin)
                if fragment is not None
                else None,
            },
            self.session_id,
        )

    def record_result(
        self,
        outcome: TaskOutcome,
        *,
        model: str | None = None,
        output: dict[str, object] | None = None,
    ) -> str | None:
        """Queue observed task termination and any authorized result fields."""
        if type(outcome) is not str or outcome not in (
            "completed",
            "failed",
            "cancelled",
        ):
            self.collector.record_gap()
            return None
        return self.collector.offer(
            {
                "kind": "task_result",
                "run_id": self.run_id,
                "outcome": outcome,
                "model": model,
                "output": output,
            },
            self.session_id,
        )

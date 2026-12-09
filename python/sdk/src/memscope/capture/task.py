"""Keep entry, request, and result capture associated with one task."""

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Literal

from memscope.capture.authentication import TaskAuthentication
from memscope.capture.collector import Collector
from memscope.capture.evidence import RecallSlot, capture_text
from memscope.capture.fields import bounded_text
from memscope.capture.fields import event_id as valid_event_id

_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_MAX_CONTENT_BYTES = 8192

type TaskOutcome = Literal["completed", "failed", "cancelled"]


def _recall_slot(origin: RecallSlot | None) -> RecallSlot | None:
    """Freeze a well-formed source-local slot claim for Core to verify."""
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


def _valid_output(output: dict[str, object]) -> bool:
    """Check that an optional output fits the Journal's structured content limit."""
    if type(output) is not dict:
        return False
    try:
        body = json.dumps(output, ensure_ascii=False, allow_nan=False)
        return len(body.encode()) <= _MAX_CONTENT_BYTES
    except TypeError, ValueError, RecursionError:
        return False


@dataclass(frozen=True)
class TaskCapture:
    """Bind entry, submitted context, and termination to one application task.

    Create at the trusted task entry and propagate this instance with the work.
    Report the boundary observations as the application encounters them.

    Attributes:
        collector: Queue associated with the registered Execution Hook.
        session_id: Trusted session identity for these observations.
        run_id: Unique identifier assigned once when the capture scope opens.
    """

    collector: Collector
    session_id: str
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()), init=False)

    def record_start(
        self,
        input_text: str | None,
        *,
        authentication: TaskAuthentication | None = None,
    ) -> str | None:
        """Queue authorized task input at entry.

        Args:
            input_text: Materialized input, or None to omit its text. Text over
                the 4096-byte UTF-8 limit is omitted in full.
            authentication: Evidence already available to the registered task
                entry. Omit when identity is unavailable or capture is
                unauthorized. Invalid values are omitted from the observation.

        Returns:
            The queued event ID, or None if capture could not enqueue it.
        """
        captured = capture_text(input_text if type(input_text) is str else None)
        if input_text is None or captured["status"] == "truncated":
            captured = {"status": "not_captured"}
        return self.collector.offer(
            {"kind": "task_started", "run_id": self.run_id, "input": captured},
            self.session_id,
            authentication=authentication.fields() if authentication else None,
        )

    def record_context(
        self, fragment: str | None, *, origin: RecallSlot | None = None
    ) -> str | None:
        """Record the memory fragment at the actual model request boundary.

        Args:
            fragment: Materialized text actually submitted, or None when
                unavailable or omitted by policy. Invalid or oversized text
                is omitted and a scoped capture gap is recorded.
            origin: Claimed native recall slot, only when the application
                observed the mapping. Invalid slots are omitted.

        Returns:
            The queued event ID, or None if capture could not enqueue it.
            Core verifies any origin against the actual recall and write.
        """
        if fragment is not None and not bounded_text(
            fragment, _MAX_CONTENT_BYTES
        ):
            self.collector.record_gap(session_id=self.session_id)
            fragment = None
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
        """Capture the application's observed terminal outcome.

        Args:
            outcome: Normal return, observed failure, or observed cancellation.
            model: Model identity if observed by the application.
            output: Authorized structured output at termination, if available.
                Invalid or oversized optional fields are omitted and a scoped
                capture gap is recorded. The terminal outcome is still queued.

        Returns:
            The queued event ID, or None if validation or enqueueing failed.
            This event records what happened at the boundary. An independent
            check establishes whether the answer was correct.
        """
        if type(outcome) is not str or outcome not in (
            "completed",
            "failed",
            "cancelled",
        ):
            self.collector.record_gap(session_id=self.session_id)
            return None
        omitted = False
        if model is not None and not bounded_text(model, 128):
            model = None
            omitted = True
        if output is not None and not _valid_output(output):
            output = None
            omitted = True
        if omitted:
            self.collector.record_gap(session_id=self.session_id)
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

"""Keep entry, request, and result capture associated with one task."""

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Literal

from memscope.capture.authentication import TaskAuthentication
from memscope.capture.collector import Collector
from memscope.capture.content import CHUNK_BYTES, FrozenContent
from memscope.capture.evidence import CapturedText, RecallSlot, capture_text
from memscope.capture.fields import bounded_text
from memscope.capture.fields import event_id as valid_event_id

_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")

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


def _task_input(text: str | None) -> CapturedText:
    """Preserve the existing authorization and size rules for task input."""
    try:
        if text is None or (
            type(text) is str
            and (len(text) > 4096 or len(text.encode()) > 4096)
        ):
            return {"status": "not_captured"}
    except UnicodeEncodeError:
        return {"status": "unavailable"}
    if type(text) is str and "\0" in text:
        return {"status": "unavailable"}
    return capture_text(text)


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
        return self.collector.offer(
            {
                "kind": "task_started",
                "input": _task_input(input_text),
            },
            self.session_id,
            run_id=self.run_id,
            authentication=authentication.fields() if authentication else None,
        )

    def record_context(
        self, fragment: str | None, *, origin: RecallSlot | None = None
    ) -> str | None:
        """Record a distinct invocation at the actual model request boundary.

        Args:
            fragment: Materialized text actually submitted, or None when
                unavailable or omitted by policy. Longer text is attached in
                chunks. A resource limit can leave the captured text partial.
            origin: Claimed native recall slot, only when the application
                observed the mapping. Invalid slots are omitted.

        Returns:
            The queued event ID, or None if capture could not enqueue it.
            Each call identifies a separate native request. Delivery retries
            preserve that identity. Core verifies any origin against recall
            and write evidence.
        """
        content: dict[str, FrozenContent] = {}
        incomplete = False
        if fragment is not None and not bounded_text(fragment, CHUNK_BYTES):
            try:
                if type(fragment) is not str or not fragment:
                    raise ValueError("Expected a nonempty submitted fragment")
                frozen = FrozenContent.text(
                    fragment, self.collector._content_budget
                )
                incomplete = not frozen.complete
                if frozen.body:
                    content["model_context"] = frozen
            except ValueError:
                incomplete = True
            fragment = None
        return self.collector._offer(
            {
                "kind": "context_use",
                "invocation_id": str(uuid.uuid4()),
                "fragment": fragment,
                "retrieval": _recall_slot(origin)
                if fragment is not None
                else None,
            },
            self.session_id,
            run_id=self.run_id,
            content=content,
            incomplete=incomplete,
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
                Longer output is attached in chunks. A resource limit can
                leave the attached output partial.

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
        incomplete = False
        if model is not None and not bounded_text(model, 128):
            model = None
            incomplete = True
        content: dict[str, FrozenContent] = {}
        if output is not None:
            try:
                captured = FrozenContent.structured(
                    output, self.collector._content_budget
                )
                if captured.complete and len(captured.body) <= CHUNK_BYTES:
                    output = json.loads(captured.body)
                else:
                    content["task_output"] = captured
                    incomplete = incomplete or not captured.complete
                    output = None
            except TypeError, ValueError, RuntimeError:
                output = None
                incomplete = True
        return self.collector._offer(
            {
                "kind": "task_result",
                "outcome": outcome,
                "model": model,
                "output": output,
            },
            self.session_id,
            run_id=self.run_id,
            content=content,
            incomplete=incomplete,
        )

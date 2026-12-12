"""Serialize task and model evidence on the existing capture transport."""

import json
import uuid
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from memscope.capture.collector import Collector
from memscope.capture.evidence.authentication import TaskAuthentication
from memscope.capture.evidence.content import CHUNK_BYTES, FrozenContent
from memscope.capture.evidence.fields import bounded_text
from memscope.capture.evidence.time import BusinessTime
from memscope.capture.evidence.types import (
    CapturedText,
    OperationStatus,
    RecallSlot,
)
from memscope.configuration import ExecutionSource

_INPUT_BYTES = 4096
_INLINE_MODEL_BYTES = 4096

type TaskOutcome = Literal["completed", "failed", "cancelled"]


class SubmittedMemory(TypedDict):
    """A fragment and its actual, source-local recall positions."""

    injected: CapturedText
    sources: list[RecallSlot]


def capture_value(value: object, budget: int) -> CapturedText:
    """Freeze permitted materialized strings or JSON within a byte limit."""
    if value is None:
        return {"status": "not_captured"}
    try:
        frozen = (
            FrozenContent.text(value, budget)
            if type(value) is str
            else FrozenContent.structured(value, budget)
        )
        if b"\0" in frozen.body:
            return {"status": "unavailable"}
        if not frozen.complete:
            return {"status": "truncated", "text": frozen.body.decode()}
        return {"status": "available", "text": frozen.body.decode()}
    except TypeError, ValueError, RuntimeError:
        return {"status": "unavailable"}


@dataclass(frozen=True, slots=True)
class TaskEvidence:
    """Capture observations at one actual task's application boundaries."""

    collector: Collector
    source: ExecutionSource
    session_id: str | None
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()), init=False)

    def start(
        self,
        input_value: object,
        principal: TaskAuthentication | None,
        business_time: BusinessTime | None,
    ) -> str | None:
        """Capture an authorized task entry and any verified source claim."""
        capture = (
            capture_value(input_value, _INPUT_BYTES)
            if self.source.capture_input
            else {"status": "not_captured"}
        )
        event_id = str(uuid.uuid4())
        time = (
            business_time.fields(
                input_value if capture["status"] == "available" else None,
                self.source.source.id,
                event_id,
            )
            if business_time is not None
            else None
        )
        return self.collector._offer(
            {"kind": "task_started", "input": capture},
            self.session_id,
            run_id=self.run_id,
            authentication=principal.fields() if principal else None,
            request_context={"business_time": time}
            if time is not None
            else None,
            event_id=event_id,
        )

    def context(
        self,
        model: object,
        request: object,
        response: object,
        memories: list[SubmittedMemory],
    ) -> str | None:
        """Queue each actual client request and its submitted memory mapping."""
        attachments: dict[str, FrozenContent] = {}
        payload: dict[str, object] = {
            "kind": "context_use",
            "invocation_id": str(uuid.uuid4()),
            "request": self._model_content(
                request, "model_request", attachments
            ),
            "response": self._model_content(
                response, "model_response", attachments
            ),
            "memories": memories,
            "mapping_coverage": "partial" if memories else "unknown",
        }
        if type(model) is str and bounded_text(model, 128):
            payload["model"] = model
        return self.collector._offer(
            payload, self.session_id, run_id=self.run_id, content=attachments
        )

    def _model_content(
        self,
        value: object,
        field_name: str,
        attachments: dict[str, FrozenContent],
    ) -> CapturedText:
        """Use transport chunks for output beyond the inline allowance."""
        if not self.source.capture_request or value is None:
            return {"status": "not_captured"}
        try:
            limit = self.collector._content_budget // 2
            captured = (
                FrozenContent.text(value, limit)
                if type(value) is str
                else FrozenContent.structured(value, limit)
            )
            if b"\0" in captured.body:
                return {"status": "unavailable"}
            if captured.complete and len(captured.body) <= _INLINE_MODEL_BYTES:
                return {"status": "available", "text": captured.body.decode()}
            if captured.body:
                attachments[field_name] = captured
                return {"status": "not_captured"}
        except TypeError, ValueError, RuntimeError:
            pass
        return {"status": "unavailable"}

    def result(self, outcome: TaskOutcome, output: object) -> str | None:
        """Capture a plain, authorized result independently of model calls."""
        attachments: dict[str, FrozenContent] = {}
        frozen_value = None
        if self.source.capture_output and output is not None:
            try:
                captured = FrozenContent.structured(
                    output, self.collector._content_budget
                )
                if captured.complete and len(captured.body) <= CHUNK_BYTES:
                    frozen_value = json.loads(captured.body)
                elif captured.body:
                    attachments["task_output"] = captured
            except TypeError, ValueError, RuntimeError:
                self.gap()
        return self.collector._offer(
            {
                "kind": "task_result",
                "outcome": outcome,
                "output": frozen_value,
            },
            self.session_id,
            run_id=self.run_id,
            content=attachments,
        )

    def tool(
        self,
        name: str,
        arguments: dict[str, object],
        result: object,
        status: OperationStatus,
    ) -> str | None:
        """Queue the observed application tool operation."""
        return self.collector.offer(
            {
                "kind": "operation",
                "name": "tool",
                "status": status,
                "inputs": {
                    "tool_name": name,
                    "arguments": capture_value(
                        arguments if self.source.capture_input else None,
                        _INLINE_MODEL_BYTES,
                    ),
                },
                "output": capture_value(
                    result
                    if self.source.capture_output and status == "returned"
                    else None,
                    _INLINE_MODEL_BYTES,
                ),
            },
            self.session_id,
            run_id=self.run_id,
            operation_id=str(uuid.uuid4()),
        )

    def gap(self) -> None:
        """Retain a missing observation under this known task identity."""
        self.collector.record_gap(
            session_id=self.session_id, run_id=self.run_id
        )

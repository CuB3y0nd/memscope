"""Keep request and result capture associated with one application task."""

import uuid
from dataclasses import dataclass, field

from .collector import Collector
from .evidence import RecallSlot


@dataclass(frozen=True)
class TaskCapture:
    """Bind capture for a single invocation at the application's task entry."""

    collector: Collector
    session_id: str
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()), init=False)

    def record_context(
        self, fragment: str | None, *, origin: RecallSlot | None = None
    ) -> str | None:
        """Record a submitted fragment with its explicitly mapped slot, if known."""
        return self.collector.offer(
            {
                "kind": "context_use",
                "run_id": self.run_id,
                "fragment": fragment,
                "retrieval": origin if fragment is not None else None,
            },
            self.session_id,
        )

    def record_result(self, model: str, output: dict[str, object]) -> str | None:
        """Record the structured task result observed by the application."""
        return self.collector.offer(
            {
                "kind": "task_result",
                "run_id": self.run_id,
                "model": model,
                "output": output,
            },
            self.session_id,
        )

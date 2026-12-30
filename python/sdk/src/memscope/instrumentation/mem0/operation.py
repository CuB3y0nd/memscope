"""Scope passive receipt and extraction evidence to an actual Mem0 call."""

from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass

from memscope.capture.collector import Collector
from memscope.capture.evidence.types import PreviousWrite
from memscope.configuration import RevisionScope
from memscope.instrumentation.scope import TaskScope


@dataclass(frozen=True, slots=True)
class MemoryCapture:
    """The registered backend and active collector selected at call entry."""

    source: str
    collector: Collector
    revision_scope: RevisionScope | None = None


@dataclass(slots=True)
class ExtractedWrites:
    """Track extraction only inside the qualified additive vector pipeline."""

    requests: int = 0
    event_id: str | None = None
    inserting: bool = False


@dataclass(slots=True)
class MemoryCall:
    """Actual native memory operation's context, when available."""

    operation_id: str
    session_id: str | None
    run_id: str | None
    collector: Collector
    revision_scope: RevisionScope | None = None
    extracted_writes: ExtractedWrites | None = None
    action: str | None = None
    update_reads: int = 0
    predecessor: tuple[str, PreviousWrite] | None = None
    write_uncertain: bool = False
    recent_messages: tuple[tuple[str, str, str | None], ...] = ()

    def record_gap(self) -> None:
        """Report missing evidence under this native operation's real scope."""
        record_gap(
            self.collector, session_id=self.session_id, run_id=self.run_id
        )


def active_task(current: ContextVar[TaskScope | None]) -> TaskScope | None:
    """Exclude prior tasks even if detached application work kept their context."""
    scope = current.get()
    return scope if scope is not None and scope._active else None


def record_gap(
    collector: Collector, *, session_id: str | None, run_id: str | None
) -> None:
    """Record an unavailable observation while preserving native behavior."""
    with suppress(Exception):
        collector.record_gap(session_id=session_id, run_id=run_id)

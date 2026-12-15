"""Configure and instrument the application's existing observation boundaries."""

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from threading import Thread
from typing import Literal, overload

from memscope.capture.collector import Collector
from memscope.capture.completion import ProducerCompletion
from memscope.capture.task import TaskEvidence
from memscope.configuration import BackendSource, Connection, Source
from memscope.delivery import check_connection, http_delivery
from memscope.instrumentation import ollama
from memscope.instrumentation.context import ContextHint, Origin
from memscope.instrumentation.instances import Placement, placement
from memscope.instrumentation.mem0 import adapter as mem0
from memscope.instrumentation.scope import TaskEntry, TaskScope


class MemScope:
    """Observe existing clients and tasks with deployment-owned write grants.

    Missing or invalid configuration leaves application calls usable. Check
    `status` and `issues` to diagnose connection and adapter availability.
    Only background workers contact the configured Journal origin.
    """

    def __init__(self) -> None:
        """Resolve settings and schedule one background check for execution."""
        self._connection: Connection | None = None
        self._issues: deque[str] = deque(maxlen=16)
        self._collectors: dict[str, Collector] = {}
        self._backends: dict[str, object] = {}
        self._current: ContextVar[TaskScope | None] = ContextVar(
            "memscope_task", default=None
        )
        self._context: ContextVar[tuple[TaskScope, ContextHint] | None] = (
            ContextVar("memscope_context", default=None)
        )
        self._closed = False
        try:
            self._connection = Connection.load()
            if self._connection.execution is not None:
                source = self._connection.execution.source
                self._collector(source)
                self._check_connection(source)
        except OSError, ValueError:
            self._issues.append("SDK configuration is unavailable or invalid.")
        except RuntimeError:
            self._issues.append("The execution capture worker is unavailable.")
        self.task = TaskEntry(self._current, self._task_evidence)

    @property
    def status(self) -> Literal["configured", "unavailable"]:
        """Report if local observation settings were successfully resolved."""
        return "configured" if self._connection is not None else "unavailable"

    @property
    def issues(self) -> tuple[str, ...]:
        """Return bounded, credential-free configuration and adapter issues."""
        return tuple(self._issues)

    @property
    def backend_sources(self) -> tuple[str, ...]:
        """Return the registered Backend Adapter identities for this client."""
        if self._connection is None:
            return ()
        return tuple(
            binding.source.id for binding in self._connection.backends.values()
        )

    @property
    def execution_source(self) -> str | None:
        """Return the configured Execution Hook identity, when available."""
        execution = self._connection.execution if self._connection else None
        return execution.source.id if execution is not None else None

    def source_of(self, component: object) -> str | None:
        """Return the source actually attached to this component by this SDK."""
        if not (mem0.supports(component) or ollama.supports(component)):
            return None
        registered = placement(component)
        return (
            registered.source
            if registered is not None and registered.owner is self
            else None
        )

    @overload
    def instrument[T](
        self, component: T, /, *, name: str | None = None
    ) -> T: ...

    @overload
    def instrument[T, U](self, first: T, second: U, /) -> tuple[T, U]: ...

    @overload
    def instrument(
        self, first: object, second: object, third: object, /, *rest: object
    ) -> tuple[object, ...]: ...

    def instrument(
        self, *components: object, name: str | None = None
    ) -> object:
        """Instrument qualified instances while preserving their native identity.

        Pass a configured name when one memory instance has ambiguous possible
        sources. A multi-instance call preserves order and matches each
        instance independently. Unsupported clients pass through unchanged.

        Raises:
            ValueError: No components were supplied, or a name was supplied for
                multiple components.
        """
        if not components or (name is not None and len(components) != 1):
            raise ValueError("Supply components and name at most one component")
        if self._connection is not None and not self._closed:
            targets = [
                self._backend_for(component, name) for component in components
            ]
            for index, (component, binding) in enumerate(
                zip(components, targets, strict=True)
            ):
                # Two new objects cannot obtain the same source by type alone.
                if binding is not None and any(
                    other is not component and targets[other_index] == binding
                    for other_index, other in enumerate(components)
                    if other_index != index
                ):
                    self._issues.append(
                        "Several instances match one backend source."
                    )
                    continue
                self._instrument(component, binding, allow_model=name is None)
        return components[0] if len(components) == 1 else components

    def _backend_for(
        self, component: object, name: str | None
    ) -> BackendSource | None:
        """Pick a unique deployment registration for a qualified memory type."""
        if (
            self._connection is None
            or not mem0.supports(component)
            or placement(component) is not None
        ):
            return None
        candidates = [
            binding
            for alias, binding in self._connection.backends.items()
            if (name is None or name == alias) and mem0.accepts_source(binding)
        ]
        return candidates[0] if len(candidates) == 1 else None

    def _instrument(
        self,
        component: object,
        binding: BackendSource | None,
        *,
        allow_model: bool,
    ) -> None:
        """Bind exact qualified implementations to their existing source grant."""
        execution = self._connection.execution if self._connection else None
        try:
            if mem0.supports(component):
                current = placement(component)
                if current is not None and current.owner is self:
                    return
                if (
                    current is not None
                    or binding is None
                    or binding.source.id in self._backends
                ):
                    self._issues.append(
                        "Memory instance has no unique unbound source."
                    )
                    return
                if mem0.instrument(
                    component,
                    Placement(self, binding.source.id, "memory"),
                    self._collector(binding.source),
                    self._current,
                ):
                    self._backends[binding.source.id] = component
                    self._check_connection(binding.source)
                    return
            elif (
                ollama.supports(component)
                and allow_model
                and execution is not None
            ):
                current = placement(component)
                if (
                    current is not None
                    and current.owner is self
                    and current.role == "model"
                ):
                    return
                if current is None and ollama.instrument(
                    component,
                    Placement(self, execution.source.id, "model"),
                    self._current,
                    self._context,
                ):
                    return
        except Exception:
            self._issues.append("The adapter could not observe this instance.")
            return
        self._issues.append(
            "Component has no qualified observation adapter or source."
        )
        scope = self._current.get()
        if scope is not None:
            scope._gap()

    @contextmanager
    def context(
        self, messages: object, *, origins: list[Origin], complete: bool = False
    ) -> Iterator[None]:
        """Declare actual message spans without rewriting the request.

        Set complete only at an assembly boundary that accounts for every
        memory insertion. The adapter verifies the actual transmitted text
        and all declared sources before reporting this coverage.
        """
        scope = self._current.get()
        token: Token[tuple[TaskScope, ContextHint] | None] | None = None
        if scope is not None and scope._active:
            try:
                token = self._context.set(
                    (
                        scope,
                        ContextHint.capture(
                            messages, origins, scope._recalls, complete=complete
                        ),
                    )
                )
            except Exception:
                scope._gap()
        try:
            yield
        finally:
            if token is not None:
                self._context.reset(token)

    def finish(self) -> dict[str, ProducerCompletion | None]:
        """Drain finite workers after application observation has stopped."""
        self._closed = True
        return {
            source: queue.finish() for source, queue in self._collectors.items()
        }

    def _task_evidence(self, session: str | None) -> TaskEvidence | None:
        """Open the existing execution queue when an actual task is observed."""
        execution = self._connection.execution if self._connection else None
        if self._closed or execution is None:
            return None
        collector = self._collectors.get(execution.source.id)
        return (
            TaskEvidence(collector, execution, session) if collector else None
        )

    def _collector(self, source: Source) -> Collector:
        """Start the source's background worker when capture first uses it."""
        existing = self._collectors.get(source.id)
        if existing is None:
            if self._connection is None:
                raise RuntimeError("Observation configuration is unavailable")
            existing = Collector(
                http_delivery(self._connection.journal_url, source.token)
            )
            self._collectors[source.id] = existing
        return existing

    def _check_connection(self, source: Source) -> None:
        """Check one enabled source without waiting or sharing the capture queue."""
        if self._connection is None:
            return
        origin = self._connection.journal_url

        def confirm() -> None:
            try:
                if check_connection(origin, source.id, source.token):
                    return
            except Exception:
                pass
            self._issues.append("The SDK connection could not be confirmed.")

        try:
            Thread(target=confirm, daemon=True).start()
        except RuntimeError:
            self._issues.append("The SDK connection check could not start.")

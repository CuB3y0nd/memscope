"""Configure and instrument the application's existing observation boundaries."""

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from threading import Event, Lock, Thread
from typing import Literal, overload

from memscope.capture.collector import Collector
from memscope.capture.completion import ProducerCompletion
from memscope.capture.task import TaskEvidence
from memscope.configuration import (
    BackendSource,
    Connection,
    Destination,
    Source,
)
from memscope.delivery import connect, http_delivery
from memscope.instrumentation import ollama
from memscope.instrumentation.context import ContextHint, Origin
from memscope.instrumentation.instances import Placement, placement
from memscope.instrumentation.mem0 import adapter as mem0
from memscope.instrumentation.scope import TaskEntry, TaskScope

_MAX_PENDING_COMPONENTS = 16


class MemScope:
    """Observe existing clients and tasks with deployment-owned write grants.

    Missing or invalid configuration leaves application calls usable. Check
    `status` and `issues` to diagnose connection and adapter availability.
    Only background workers contact the configured Journal origin.
    """

    def __init__(
        self, *, url: str | None = None, token: str | None = None
    ) -> None:
        """Start one background connection to the configured Journal.

        Args:
            url: Override MEMSCOPE_URL or the loopback default.
            token: Override MEMSCOPE_SDK_TOKEN with a deployment-issued SDK token.
        """
        self._connection: Connection | None = None
        self._destination: Destination | None = None
        self._issues: deque[str] = deque(maxlen=16)
        self._collectors: dict[str, Collector] = {}
        self._backend: object | None = None
        self._pending: list[tuple[object, ...]] = []
        self._lock = Lock()
        self._settled = Event()
        self._current: ContextVar[TaskScope | None] = ContextVar(
            "memscope_task", default=None
        )
        self._context: ContextVar[tuple[TaskScope, ContextHint] | None] = (
            ContextVar("memscope_context", default=None)
        )
        self._closed = False
        self.task = TaskEntry(self._current, self._task_evidence)
        try:
            self._destination = Destination.resolve(url, token)
            Thread(
                target=self._connect, args=(self._destination,), daemon=True
            ).start()
        except ValueError:
            self._issues.append(
                "The SDK URL or token is unavailable or invalid."
            )
            self._settled.set()
        except RuntimeError:
            self._issues.append("The SDK connection worker could not start.")
            self._settled.set()

    @property
    def status(self) -> Literal["connecting", "connected", "unavailable"]:
        """Report connection negotiation separately from observation delivery."""
        if self._closed:
            return "unavailable"
        if not self._settled.is_set():
            return "connecting"
        return "connected" if self._connection is not None else "unavailable"

    @property
    def issues(self) -> tuple[str, ...]:
        """Return bounded, credential-free configuration and adapter issues."""
        with self._lock:
            return tuple(self._issues)

    def wait_until_ready(self, timeout: float) -> bool:
        """Wait at application startup for the connection and pending attachments.

        Finite workloads may use a bounded startup wait before admitting their
        first operation. A successful connection does not prove capture coverage.
        Ordinary Target operations never wait for this signal.
        """
        return self._settled.wait(timeout) and self.status == "connected"

    def _connect(self, destination: Destination) -> None:
        """Publish the approved grants and finish deferred instance attachment."""
        try:
            connection = connect(destination)
            grants = (
                connection.backend.source if connection.backend else None,
                connection.execution.source if connection.execution else None,
            )
            if any(
                source is not None and source.token == destination.token
                for source in grants
            ):
                raise ValueError("SDK token cannot be a source grant")
            with self._lock:
                if self._closed:
                    return
                if connection.execution is not None:
                    self._collector(connection.execution.source)
                self._connection = connection
                for components in self._pending:
                    self._instrument_components(components)
        except Exception:
            with self._lock:
                self._issues.append(
                    "The SDK connection could not be confirmed."
                )
        finally:
            with self._lock:
                self._pending.clear()
                self._settled.set()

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
    def instrument[T](self, component: T, /) -> T: ...

    @overload
    def instrument[T, U](self, first: T, second: U, /) -> tuple[T, U]: ...

    @overload
    def instrument(
        self, first: object, second: object, third: object, /, *rest: object
    ) -> tuple[object, ...]: ...

    def instrument(self, *components: object) -> object:
        """Observe qualified instances and return them with native identity.

        When the SDK is connecting, remember the requested attachments without
        holding up application startup. Earlier calls may go unobserved.
        Unqualified or unavailable instrumentation preserves native behavior.

        Raises:
            ValueError: No instances were supplied.
        """
        if not components:
            raise ValueError("Supply at least one instance")
        with self._lock:
            if not self._closed:
                if self._connection is not None:
                    self._instrument_components(components)
                elif not self._settled.is_set():
                    count = sum(len(group) for group in self._pending)
                    if count + len(components) <= _MAX_PENDING_COMPONENTS:
                        self._pending.append(components)
                    else:
                        self._issues.append(
                            "Too many instances awaiting SDK connection."
                        )
        return components[0] if len(components) == 1 else components

    def _instrument_components(self, components: tuple[object, ...]) -> None:
        """Attach to one qualified backend and any supported model clients."""
        binding = self._connection.backend if self._connection else None
        if binding is not None and not mem0.accepts_source(binding):
            binding = None
        stores = {
            id(component)
            for component in components
            if mem0.supports(component) and placement(component) is None
        }
        if len(stores) > 1:
            self._issues.append(
                "Several memory instances match the registered backend."
            )
            binding = None
        for component in components:
            self._instrument(component, binding)

    def _instrument(
        self,
        component: object,
        binding: BackendSource | None,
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
                    or self._backend is not None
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
                    self._backend = component
                    return
            elif ollama.supports(component) and execution is not None:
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
        with self._lock:
            self._closed = True
            self._pending.clear()
            self._settled.set()
            collectors = tuple(self._collectors.items())
        return {source: queue.finish() for source, queue in collectors}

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
            if self._destination is None:
                raise RuntimeError("SDK destination is unavailable")
            existing = Collector(
                http_delivery(self._destination.url, source.token)
            )
            self._collectors[source.id] = existing
        return existing

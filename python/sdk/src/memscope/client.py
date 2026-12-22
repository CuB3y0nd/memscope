"""Configure and instrument the application's existing observation boundaries."""

from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal, overload
from weakref import WeakKeyDictionary, WeakSet

from memscope.capture.collector import Collector
from memscope.capture.completion import ProducerCompletion
from memscope.capture.task import TaskEvidence
from memscope.configuration import (
    Connection,
    Destination,
    Source,
)
from memscope.delivery import connect, http_delivery
from memscope.instrumentation import openai_chat
from memscope.instrumentation.context import ContextHint, Origin
from memscope.instrumentation.instances import (
    Placement,
    attachment_lock,
    placement,
)
from memscope.instrumentation.mem0 import adapter as mem0
from memscope.instrumentation.mem0.operation import MemoryCapture
from memscope.instrumentation.scope import TaskEntry, TaskScope
from memscope.protection import MemoryUsePaused, PlannedRecall, Protection

_MAX_PENDING_ATTACHMENTS = 16


class MemScope:
    """Observe existing clients and tasks with deployment-owned write grants.

    Missing or invalid configuration leaves application calls usable. Check
    `status` and `issues` to diagnose connection and adapter availability.
    Only background workers contact the configured Journal origin. An
    explicit local protection capability can pause a declared context.
    """

    def __init__(
        self,
        *,
        url: str | None = None,
        token: str | None = None,
        protection_socket: Path | None = None,
    ) -> None:
        """Start one background connection to the configured Journal.

        Args:
            url: Override MEMSCOPE_URL or the loopback default.
            token: Override MEMSCOPE_SDK_TOKEN with a deployment-issued SDK token.
            protection_socket: An optional owner-managed Unix socket that
                publishes the local protection index. The launcher may supply it.
        """
        self._protection = Protection.configured(protection_socket)
        self._connection: Connection | None = None
        self._destination: Destination | None = None
        self._issues: deque[str] = deque(maxlen=16)
        self._collectors: dict[str, Collector] = {}
        self._backend: object | None = None
        self._backend_capture: MemoryCapture | None = None
        self._backend_extraction: Callable[[], None] | None = None
        self._model_stores: WeakKeyDictionary[object, WeakSet[object]] = (
            WeakKeyDictionary()
        )
        self._pending_attachments: list[Placement] = []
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
        """Wait at startup for capture grants and the opt-in protection index.

        Finite workloads may use a bounded startup wait before admitting their
        first operation. A successful connection does not prove capture coverage.
        Ordinary Target operations never wait for this signal.
        """
        deadline = monotonic() + timeout
        return (
            self._settled.wait(timeout)
            and self.status == "connected"
            and (
                self._protection is None
                or self._protection.wait_until_ready(
                    max(0, deadline - monotonic())
                )
            )
        )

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
                if self._backend is not None:
                    self._start_backend(connection)
                self._resolve_attachments(connection)
                self._connection = connection
                self._settled.set()
        except Exception:
            with self._lock:
                self._resolve_attachments(None)
                self._issues.append(
                    "The SDK connection could not be confirmed."
                )
                self._settled.set()

    @property
    def execution_source(self) -> str | None:
        """Return the configured Execution Hook identity, when available."""
        execution = self._connection.execution if self._connection else None
        return execution.source.id if execution is not None else None

    def source_of(self, component: object) -> str | None:
        """Return the source actually attached to this component by this SDK."""
        if not (mem0.supports(component) or openai_chat.supports(component)):
            return None
        registered = placement(component)
        if registered is None or registered.owner is not self:
            return None
        if registered.role == "model":
            return (
                self.execution_source
                if self._can_observe_model(component)
                else None
            )
        binding = self._memory_capture()
        return binding.source if binding else None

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

        Install locally qualified wrappers before returning the instances.
        Until the background connection succeeds, they forward native calls
        without capturing evidence.

        Raises:
            ValueError: No instances were supplied.
        """
        if not components:
            raise ValueError("Supply at least one instance")
        with self._lock:
            if not self._closed and (
                self._connection is not None or not self._settled.is_set()
            ):
                self._instrument_components(components)
        return components[0] if len(components) == 1 else components

    def _instrument_components(self, components: tuple[object, ...]) -> None:
        """Attach to one locally qualified backend and supported model clients."""
        with attachment_lock:
            stores = {
                id(component): component
                for component in components
                if mem0.supports(component)
            }
            for store in stores.values():
                provider = mem0.extraction_client(store)
                if openai_chat.supports(provider):
                    self._model_stores.setdefault(provider, WeakSet()).add(
                        store
                    )
            unbound = sum(placement(store) is None for store in stores.values())
            if unbound > 1:
                self._issues.append(
                    "Several memory instances match the registered backend."
                )
            models = tuple(
                component
                for component in components
                if openai_chat.supports(component)
            )
            for component in models:
                self._instrument(component, allow_backend=False, models=models)
            for component in components:
                if not any(component is model for model in models):
                    self._instrument(
                        component, allow_backend=unbound <= 1, models=models
                    )

    def _instrument(
        self,
        component: object,
        *,
        allow_backend: bool,
        models: tuple[object, ...],
    ) -> None:
        """Install locally verified wrappers that are inert until grants are active."""
        pending = self._connection is None
        if (
            pending
            and len(self._pending_attachments) >= _MAX_PENDING_ATTACHMENTS
        ):
            self._issues.append("Too many instances awaiting SDK connection.")
            return
        marker: Placement | None = None
        try:
            if mem0.supports(component):
                current = placement(component)
                if current is not None and current.owner is self:
                    return
                if (
                    current is not None
                    or not allow_backend
                    or self._backend is not None
                ):
                    self._issues.append(
                        "Memory instance has no unique unbound source."
                    )
                    return
                if self._connection is not None and (
                    self._connection.backend is None
                    or not mem0.accepts_source(self._connection.backend)
                ):
                    self._issues.append(
                        "The Journal did not approve this memory adapter."
                    )
                    return
                marker = Placement(self, "memory", pending)
                extraction = mem0.instrument(
                    component,
                    marker,
                    self._memory_capture,
                    self._current,
                    ()
                    if self._connection is not None
                    and self._connection.execution is None
                    else models,
                )
                if extraction is not None:
                    if pending:
                        self._pending_attachments.append(marker)
                        self._backend_extraction = extraction
                    self._backend = component
                    if self._connection is not None:
                        self._start_backend(self._connection)
                    return
            elif openai_chat.supports(component):
                current = placement(component)
                if (
                    current is not None
                    and current.owner is self
                    and current.role == "model"
                ):
                    return
                if (
                    self._connection is not None
                    and self._connection.execution is None
                ):
                    self._issues.append(
                        "The Journal did not approve execution capture."
                    )
                    return
                marker = Placement(self, "model", pending)
                if current is None and openai_chat.instrument(
                    component,
                    marker,
                    self._current,
                    self._context,
                    lambda: self._can_observe_model(component),
                ):
                    if pending:
                        self._pending_attachments.append(marker)
                    return
        except Exception:
            if marker is not None:
                marker.release()
            self._issues.append("The adapter could not observe this instance.")
            return
        self._issues.append(
            "Component has no qualified observation adapter or source."
        )
        scope = self._current.get()
        if scope is not None:
            scope._gap()

    def _resolve_attachments(self, connection: Connection | None) -> None:
        """Release provisional placements without a negotiated source grant."""
        with attachment_lock:
            for marker in self._pending_attachments:
                approved = connection is not None and (
                    self._backend_capture is not None
                    if marker.role == "memory"
                    else connection.execution is not None
                )
                if approved:
                    marker.approve()
                else:
                    marker.release()
                    if marker.role == "memory":
                        self._backend = None
            self._pending_attachments.clear()
            extraction, self._backend_extraction = (
                self._backend_extraction,
                None,
            )
            if connection is not None:
                if (
                    extraction is not None
                    and self._backend_capture is not None
                    and connection.execution is None
                ):
                    extraction()
                if any(
                    (model_placement := placement(provider)) is not None
                    and model_placement.owner is self
                    and model_placement.role == "model"
                    and not self._can_observe_model(provider)
                    for provider in tuple(self._model_stores)
                ):
                    self._issues.append(
                        "Use a separate application model client to observe execution without the memory backend."
                    )

    def _can_observe_model(self, component: object) -> bool:
        """Capture a shared provider only when its native callers are observed."""
        stores = self._model_stores.get(component)
        return not stores or (
            self._backend_capture is not None
            and len(stores) == 1
            and self._backend in stores
        )

    def _start_backend(self, connection: Connection) -> None:
        """Activate an installed backend only when its local adapter is approved."""
        binding = connection.backend
        if binding is None or not mem0.accepts_source(binding):
            self._issues.append(
                "The Journal did not approve this memory adapter."
            )
            return
        self._backend_capture = MemoryCapture(
            binding.source.id,
            self._collector(binding.source),
            binding.revision_scope,
        )

    def _memory_capture(self) -> MemoryCapture | None:
        """Freeze the active registration at the original native call boundary."""
        return (
            self._backend_capture
            if self._settled.is_set() and not self._closed
            else None
        )

    def reviewed_slots(self, result: object, positions: list[int]) -> list[int]:
        """Select optional recall slots whose exact versions passed protection.

        Use the original result of a recall from the current task. With no
        protection, every requested position is returned. When protection is
        enabled, positions with no applicable pass are omitted. The application
        decides whether it has enough independent input to proceed. Keep the
        original result for capture and declare only the final spans in context.
        """
        if (protection := self._protection) is None:
            return positions.copy()
        scope = self._current.get()
        if scope is None or not scope._active or scope._evidence is None:
            return []
        candidates = [
            recall for recall in scope._recalls if recall.result is result
        ]
        if len(candidates) != 1:
            return []
        slots: list[int] = []
        proofs: list[PlannedRecall] = []
        for position in positions:
            if (proof := candidates[0].planned_at(position)) is not None:
                slots.append(position)
                proofs.append(proof)
        selected, _ = protection.select(
            scope._evidence.source.source.id, proofs
        )
        return [slots[index] for index in selected]

    @contextmanager
    def context(
        self,
        messages: object,
        *,
        origins: list[Origin],
        complete: bool = False,
        require_memory: bool = False,
    ) -> Iterator[None]:
        """Declare planned message spans before starting the client or framework.

        Set complete only at an assembly boundary that accounts for every
        memory insertion. The adapter verifies the actual transmitted text
        and all declared sources before reporting this coverage.
        With protection, require_memory also pauses when no memory can be
        supplied. Use it for tasks that depend on memory to answer.

        Raises:
            MemoryUsePaused: Enabled protection held the declared context
                before any code inside this scope was started.
        """
        scope = self._current.get()
        token: Token[tuple[TaskScope, ContextHint] | None] | None = None
        hint = None
        if scope is not None and scope._active:
            try:
                hint = ContextHint.capture(
                    messages, origins, scope._recalls, complete=complete
                )
                token = self._context.set((scope, hint))
            except Exception:
                scope._gap()
        try:
            if (protection := self._protection) is not None:
                if require_memory and not origins:
                    raise MemoryUsePaused()
                if origins:
                    if hint is None or scope is None or scope._evidence is None:
                        raise MemoryUsePaused()
                    recalls = hint.planned_recalls(messages, origins)
                    if recalls is None:
                        raise MemoryUsePaused()
                    protection.check(scope._evidence.source.source.id, recalls)
            yield
        finally:
            if token is not None:
                self._context.reset(token)

    def finish(self) -> dict[str, ProducerCompletion | None]:
        """Drain finite workers after application observation has stopped."""
        with self._lock:
            self._closed = True
            self._resolve_attachments(None)
            self._settled.set()
            collectors = tuple(self._collectors.items())
        if self._protection is not None:
            self._protection.close()
        return {source: queue.finish() for source, queue in collectors}

    def _task_evidence(self, session: str | None) -> TaskEvidence | None:
        """Open the existing execution queue when an actual task is observed."""
        execution = self._connection.execution if self._connection else None
        if self._closed or not self._settled.is_set() or execution is None:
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

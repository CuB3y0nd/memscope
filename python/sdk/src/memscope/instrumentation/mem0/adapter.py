"""Observe Mem0 mutations and recall at existing native call boundaries."""

import asyncio
import uuid
from collections.abc import Callable
from contextlib import suppress
from contextvars import ContextVar
from functools import wraps
from typing import TYPE_CHECKING, cast

from memscope.capture.collector import Collector
from memscope.capture.evidence.fields import (
    MAX_MEMORY_TEXT_BYTES,
    MAX_RECALL_HITS,
    MAX_RECALL_QUERY_BYTES,
    bounded_text,
)
from memscope.capture.evidence.types import RecallHit, RecallSlot
from memscope.capture.memory import record_recall
from memscope.configuration import BackendSource
from memscope.instrumentation.context import RecallEvidence
from memscope.instrumentation.instances import (
    Placement,
    argument,
    attach,
    concrete,
    installed,
    native_memory_call,
    placement,
)
from memscope.instrumentation.mem0.extraction import (
    observe_extraction,
    observe_history,
)
from memscope.instrumentation.mem0.operation import (
    ExtractedWrites,
    MemoryCall,
    MemoryCapture,
    active_task,
    record_gap,
)
from memscope.instrumentation.mem0.receipts import (
    observe_receipts,
    point_identity,
)
from memscope.instrumentation.mem0.revisions import (
    SearchRevisions,
    observe_candidates,
)
from memscope.instrumentation.openai_chat import qualified_sync_client
from memscope.instrumentation.scope import TaskScope

if TYPE_CHECKING:
    from qdrant_client import QdrantClient

# This pair was qualified together. The installed distributions and the binding
# both have to match before trusting the observed method and receipt shapes.
_MEM0_VERSION = "2.2.1"
_QDRANT_CLIENT_VERSION = "1.20.0"
_MAX_COLLECTION_NAME_BYTES = 256


def supports(value: object) -> bool:
    """Match the exact supported Mem0 memory client, with no speculative adapter."""
    return concrete(value, "mem0.memory.main", "Memory")


def accepts_source(binding: BackendSource) -> bool:
    """Match a deployment binding to the Mem0 behavior actually qualified."""
    return binding.adapter == "mem0" and binding.version == _MEM0_VERSION


def extraction_client(store: object) -> object:
    """Return the existing provider owned by a qualified native memory client."""
    return getattr(getattr(store, "llm", None), "client", None)


def instrument(
    store: object,
    marker: Placement,
    capture: Callable[[], MemoryCapture | None],
    current: ContextVar[TaskScope | None],
    models: tuple[object, ...],
) -> Callable[[], None] | None:
    """Install native observations and return the potential extraction attachment."""
    if not installed("mem0ai", _MEM0_VERSION) or not installed(
        "qdrant-client", _QDRANT_CLIENT_VERSION
    ):
        return None
    vector = getattr(store, "vector_store", None)
    if not concrete(vector, "mem0.vector_stores.qdrant", "Qdrant"):
        return None
    qdrant = getattr(vector, "client", None)
    collection = getattr(vector, "collection_name", None)
    if (
        not concrete(qdrant, "qdrant_client.qdrant_client", "QdrantClient")
        or placement(qdrant) is not None
        or not bounded_text(collection, _MAX_COLLECTION_NAME_BYTES)
    ):
        return None

    # Embedded Qdrant returns placeholder positions. Even a valid registration
    # cannot turn its counters into comparable server-side revisions.
    remote = concrete(
        getattr(qdrant, "_client", None),
        "qdrant_client.qdrant_remote",
        "QdrantRemote",
    )
    calls: ContextVar[MemoryCall | None] = ContextVar(
        "memscope_memory_operation", default=None
    )
    searches: ContextVar[SearchRevisions | None] = ContextVar(
        "memscope_search_revisions", default=None
    )
    methods = {
        name: _mutation_call(
            name, getattr(store, name), calls, current, capture
        )
        for name in ("add", "update", "delete")
    }
    search = cast("Callable[..., object]", getattr(store, "search", None))

    @wraps(search)
    def observed_search(*args: object, **kwargs: object) -> object:
        """Observe the actual returned order and leave the result object intact."""
        binding = capture()
        if binding is None:
            return search(*args, **kwargs)
        collector = binding.collector
        scope = active_task(current)

        def gap() -> None:
            record_gap(
                collector,
                session_id=scope.session_id if scope is not None else None,
                run_id=scope.run_id if scope is not None else None,
            )

        registration = binding.revision_scope if remote else None
        revisions = (
            SearchRevisions(registration)
            if registration is not None
            and registration.native_scope == collection
            else None
        )
        token = searches.set(revisions)
        native_token = native_memory_call.set(gap)
        try:
            result = search(*args, **kwargs)
        finally:
            native_memory_call.reset(native_token)
            searches.reset(token)
        try:
            query = argument(args, kwargs, 0, "query")
            if not bounded_text(
                query, MAX_RECALL_QUERY_BYTES
            ) or not _observe_recall(
                collector, binding.source, query, result, scope, revisions
            ):
                gap()
        except Exception:
            gap()
        return result

    observe_receipts(
        cast("QdrantClient", qdrant), marker, collection, calls, remote=remote
    )
    provider = extraction_client(store)

    def attach_extraction() -> None:
        """Attach extraction only if the provider is qualified and unclaimed."""
        if qualified_sync_client(provider) and placement(provider) is None:
            observe_extraction(provider, marker, calls)

    if not any(provider is model for model in models):
        attach_extraction()
    add_vectors = getattr(store, "_add_to_vector_store", None)
    persist = getattr(vector, "insert", None)
    vector_methods: dict[str, object] = {}
    dense = getattr(vector, "search", None)
    if (
        remote
        and callable(dense)
        and placement(vector) is None
        and getattr(dense, "__func__", None)
        is getattr(type(vector), "search", None)
        and getattr(search, "__func__", None)
        is getattr(type(store), "search", None)
    ):
        vector_methods["search"] = observe_candidates(
            dense, searches, vector, qdrant
        )
    if (
        callable(add_vectors)
        and callable(persist)
        and placement(vector) is None
        and getattr(add_vectors, "__func__", None)
        is getattr(type(store), "_add_to_vector_store", None)
        and getattr(persist, "__func__", None)
        is getattr(type(vector), "insert", None)
    ):
        methods["_add_to_vector_store"] = _observe_additive_writes(
            add_vectors, calls
        )
        vector_methods["insert"] = _observe_vector_insert(persist, calls)
    if vector_methods:
        attach(vector, marker, vector_methods)
    history = getattr(store, "db", None)
    read_history = getattr(history, "get_last_messages", None)
    if (
        concrete(history, "mem0.memory.storage", "SQLiteManager")
        and placement(history) is None
        and callable(read_history)
        and getattr(read_history, "__func__", None)
        is getattr(type(history), "get_last_messages", None)
    ):
        attach(
            history,
            marker,
            {"get_last_messages": observe_history(read_history, calls)},
        )
    attach(store, marker, {**methods, "search": observed_search})
    return attach_extraction


def _observe_additive_writes(
    native: Callable[..., object], calls: ContextVar[MemoryCall | None]
) -> Callable[..., object]:
    """Qualify the pinned infer=True method that persists one extraction's output."""

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        call = calls.get()
        if call is None or argument(args, kwargs, 3, "infer") is not True:
            return native(*args, **kwargs)
        previous = call.extracted_writes
        call.extracted_writes = ExtractedWrites()
        try:
            return native(*args, **kwargs)
        finally:
            call.extracted_writes = previous

    return observe


def _observe_vector_insert(
    native: Callable[..., object], calls: ContextVar[MemoryCall | None]
) -> Callable[..., object]:
    """Recognize the vector insert phase without intercepting other writes."""

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        call = calls.get()
        extracted = call.extracted_writes if call is not None else None
        if extracted is None:
            return native(*args, **kwargs)
        previous = extracted.inserting
        extracted.inserting = True
        try:
            return native(*args, **kwargs)
        finally:
            extracted.inserting = previous

    return observe


def _mutation_call(
    action: str,
    native: Callable[..., object],
    calls: ContextVar[MemoryCall | None],
    current: ContextVar[TaskScope | None],
    capture: Callable[[], MemoryCapture | None],
) -> Callable[..., object]:
    """Provide actual call scope while forwarding the original invocation once."""

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        binding = capture()
        if binding is None:
            return native(*args, **kwargs)
        collector = binding.collector
        scope = active_task(current)
        native_session = kwargs.get("run_id")
        session = (
            scope.session_id
            if scope is not None
            else native_session
            if bounded_text(native_session, 128)
            else None
        )
        call = MemoryCall(
            str(uuid.uuid4()),
            session,
            scope.run_id if scope is not None else None,
            collector,
            revision_scope=binding.revision_scope,
            action=action,
        )
        token = calls.set(call)
        marker = native_memory_call.set(call.record_gap)
        try:
            return native(*args, **kwargs)
        except (Exception, asyncio.CancelledError) as error:
            # A receipt may already have committed. Record the enclosing
            # failure separately, without exception text or any retry.
            with suppress(Exception):
                collector.offer(
                    {
                        "kind": "operation",
                        "name": "memory",
                        "status": "cancelled"
                        if issubclass(type(error), asyncio.CancelledError)
                        else "failed",
                        "inputs": {"action": action},
                        "output": {"status": "not_captured"},
                    },
                    call.session_id,
                    operation_id=call.operation_id,
                    run_id=call.run_id,
                )
            raise
        finally:
            native_memory_call.reset(marker)
            calls.reset(token)

    return observe


def _observe_recall(
    collector: Collector,
    source: str,
    query: str,
    result: object,
    scope: TaskScope | None,
    revisions: SearchRevisions | None,
) -> bool:
    """Always preserve the actual returned order, even without a revision.

    Mem0 drops the point revision while ranking. Only a qualified native
    response from this call can supply the optional position for Core.
    """
    if type(result) is not dict:
        return False
    raw_hits = result.get("results")
    if type(raw_hits) is not list or len(raw_hits) > MAX_RECALL_HITS:
        return False
    hits = cast("list[object]", raw_hits)
    captured: list[RecallHit] = []
    original_items = tuple(hits)
    for item in original_items:
        if type(item) is not dict:
            return False
        native_id = point_identity(item.get("id"))
        text = item.get("memory")
        if native_id is None or not bounded_text(text, MAX_MEMORY_TEXT_BYTES):
            return False
        captured.append(
            {
                "native_id": native_id,
                "text": text,
                "native_revision": (
                    revisions.resolve(native_id, text)
                    if revisions is not None
                    else None
                ),
            }
        )
    event = record_recall(
        collector,
        query,
        captured,
        operation_id=str(uuid.uuid4()),
        session_id=scope.session_id if scope is not None else None,
        run_id=scope.run_id if scope is not None else None,
    )
    if event is not None and scope is not None:
        slots: tuple[RecallSlot, ...] = tuple(
            {
                "source_id": source,
                "event_id": event,
                "position": index,
                "native_id": hit["native_id"],
            }
            for index, hit in enumerate(captured)
        )

        def matches_slot(position: int) -> bool:
            """Recheck the exact returned object and its frozen identity and body."""
            if result.get("results") is not hits:
                return False
            try:
                item = hits[position]
            except IndexError:
                return False
            if type(item) is not dict or item is not original_items[position]:
                return False
            text = item.get("memory")
            return (
                point_identity(item.get("id"))
                == captured[position]["native_id"]
                and type(text) is str
                and text == captured[position]["text"]
            )

        scope._remember(
            RecallEvidence(result, event, slots, matches_slot, tuple(captured))
        )
    return True

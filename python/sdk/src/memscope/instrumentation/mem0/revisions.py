"""Bind a Mem0 search to the scored points returned by its dense query."""

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps

from memscope.capture.evidence.fields import MAX_RECALL_HITS
from memscope.capture.evidence.types import NativeRevision
from memscope.configuration import RevisionScope
from memscope.instrumentation.mem0.receipts import point_identity

# The qualified search fetches max(60, 4 * requested) candidates before
# filtering and reranking. Leave larger or custom pools unlinked.
_MAX_CANDIDATES = max(60, 4 * MAX_RECALL_HITS)


@dataclass(slots=True)
class SearchRevisions:
    """Short-lived evidence from one call. Never reuse across searches.

    Only the dense search supplies payloads in the qualified implementation.
    Keyword and entity searches can affect rank but do not supply the text.
    """

    scope: RevisionScope
    _observed: bool = False
    _points: dict[str, tuple[str, NativeRevision]] | None = None

    def observe(self, result: object) -> None:
        """Retain only a unique set of typed hits from one native query."""
        self._points = None
        if self._observed:
            return
        self._observed = True
        if type(result) is not list or len(result) > _MAX_CANDIDATES:
            return
        from qdrant_client.models import ScoredPoint

        points: dict[str, tuple[str, NativeRevision]] = {}
        for point in result:
            if type(point) is not ScoredPoint:
                return
            identity = point_identity(point.id)
            if identity is None or identity in points:
                return
            revision = self.scope.revision(point.version)
            payload = point.payload
            if revision is None or type(payload) is not dict:
                return
            text = payload.get("data")
            # Keep the existing string by reference until search returns.
            # Only the final returned hits need validation and serialization.
            if type(text) is not str:
                return
            points[identity] = text, revision
        self._points = points

    def resolve(self, native_id: str, text: str) -> NativeRevision | None:
        """Match the returned item after Mem0 has filtered and reordered hits."""
        point = self._points.get(native_id) if self._points else None
        return point[1] if point is not None and point[0] == text else None


def observe_candidates(
    native: Callable[..., object],
    active: ContextVar[SearchRevisions | None],
    vector: object,
    client: object,
) -> Callable[..., object]:
    """Observe the unmodified return from the bound vector store once."""

    @wraps(native)
    def observe(*args: object, **kwargs: object) -> object:
        search = active.get()
        result = native(*args, **kwargs)
        if search is not None:
            try:
                collection = getattr(vector, "collection_name", None)
                if (
                    type(collection) is str
                    and collection == search.scope.native_scope
                    and getattr(vector, "client", None) is client
                ):
                    search.observe(result)
                else:
                    search.observe(None)
            except Exception:
                # An unsupported candidate must not change the actual return.
                search.observe(None)
        return result

    return observe

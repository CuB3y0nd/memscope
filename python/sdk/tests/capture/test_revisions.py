"""Qualify the original search result before resolving a returned Mem0 hit."""

from contextvars import ContextVar
from types import SimpleNamespace

import pytest
from memscope.configuration import Connection, RevisionScope
from memscope.instrumentation.mem0.revisions import (
    SearchRevisions,
    observe_candidates,
)
from qdrant_client.models import ScoredPoint

_SCOPE = RevisionScope("inventory", "3ad70c5e-51d7-439b-aa15-b0955a3f5376")


def _point(identity: int, version: int) -> ScoredPoint:
    """Make identical bodies differ only by their native identity and version."""
    return ScoredPoint(
        id=identity, version=version, payload={"data": "same"}, score=0.5
    )


def test_reranking_and_repeated_bodies_keep_native_identity() -> None:
    """Resolve a reordered subset by ID and body with full-width positions."""
    search = SearchRevisions(_SCOPE)
    search.observe([_point(10, 0), _point(20, 2**64 - 1)])
    assert search.resolve("20", "same") == _SCOPE.revision(2**64 - 1)
    assert search.resolve("10", "same") == _SCOPE.revision(0)
    assert search.resolve("20", "changed") is None
    assert search.resolve("30", "same") is None

    # A second native result in the same operation destroys uniqueness.
    search.observe([_point(20, 1)])
    assert search.resolve("10", "same") is None
    assert search.resolve("20", "same") is None


def test_ambiguous_search_preserves_the_call_without_a_revision() -> None:
    """Do not select one of two matching IDs or retry the native call."""
    client = object()
    vector = SimpleNamespace(collection_name="inventory", client=client)
    active: ContextVar[SearchRevisions | None] = ContextVar("active")
    search = SearchRevisions(_SCOPE)
    active.set(search)
    result = [_point(10, 1), _point(10, 2)]
    calls: list[object] = []

    def native(arg: object) -> list[ScoredPoint]:
        calls.append(arg)
        return result

    observed = observe_candidates(native, active, vector, client)
    arg = object()
    assert observed(arg) is result
    assert calls == [arg]
    assert search.resolve("10", "same") is None


def test_revision_grant_is_explicit_and_requires_a_lifetime() -> None:
    """A normal SDK connection never invents a registration or coerces a counter."""
    backend: dict[str, object] = {
        "source": {"id": "store", "ingest_token": "x" * 32},
        "adapter": "mem0",
        "version": "2.2.1",
    }
    response = {"backend": backend, "execution": None}
    ordinary = Connection.from_response(response).backend
    assert ordinary is not None and ordinary.revision_scope is None
    scope = {"native_scope": _SCOPE.native_scope, "scope_lifecycle": "invalid"}
    backend["revision_scope"] = scope
    with pytest.raises(ValueError, match="revision registration"):
        Connection.from_response(response)
    scope["scope_lifecycle"] = _SCOPE.scope_lifecycle
    qualified = Connection.from_response(response).backend
    assert qualified is not None and qualified.revision_scope == _SCOPE
    for value in (True, -1, 2**64, "0"):
        assert _SCOPE.revision(value) is None

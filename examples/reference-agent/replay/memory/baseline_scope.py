"""Check visible scope membership for the pinned Mem0 baseline stores."""

import sqlite3
from contextlib import closing
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, ExtendedPointId, VectorParams

from replay.profile import PROFILE


def _escape_scope_value(value: str) -> str:
    """Encode delimiters using the Mem0 2.2.1 SQLite session format."""
    return value.replace("%", "%25").replace("&", "%26").replace("=", "%3D")


def _verify_entity_links(
    qdrant: QdrantClient,
    collection: str,
    scope: str,
    live_records: dict[str, str],
) -> None:
    """Require pinned entity payloads linked to live memories in the same session."""
    vectors = qdrant.get_collection(collection).config.params.vectors
    if (
        not isinstance(vectors, VectorParams)
        or vectors.size != PROFILE["embedding"]["dimensions"]
        or vectors.distance != Distance.COSINE
        or not vectors.on_disk
    ):
        raise ValueError(
            "Baseline contains an unsupported auxiliary entity collection"
        )

    expected_fields = {
        "data",
        "entity_type",
        "linked_memory_ids",
        "user_id",
        "run_id",
    }
    offset: ExtendedPointId | None = None
    while True:
        points, offset = qdrant.scroll(
            collection, offset=offset, limit=256, with_vectors=False
        )
        for point in points:
            payload = point.payload or {}
            session = payload.get("run_id")
            links = payload.get("linked_memory_ids")
            if (
                payload.keys() != expected_fields
                or payload["user_id"] != scope
                or not isinstance(session, str)
                or not all(
                    isinstance(value, str) and value.strip()
                    for value in (payload["data"], payload["entity_type"])
                )
                or not isinstance(links, list)
                or not links
                or any(
                    not isinstance(link, str)
                    or live_records.get(link) != session
                    for link in links
                )
                or len(links) != len(set(links))
            ):
                raise ValueError(
                    "Baseline contains an out-of-scope or unverified entity link"
                )
        if offset is None:
            break


def verify_visible_scope(
    qdrant: QdrantClient,
    collection: str,
    history: Path,
    *,
    scope: str,
    session_ids: tuple[str, ...],
    entity_collection: str | None = None,
) -> None:
    """Reject visible native data outside one admitted Reference Target history.

    The trusted caller maintains quiescence and supplies stores created for
    exclusive authorized use. This checks the pinned schema's live, readable
    records. It provides neither authorization nor physical data scrubbing.
    """
    allowed_sessions = set(session_ids)
    live_records: dict[str, str] = {}
    offset: ExtendedPointId | None = None
    while True:
        points, offset = qdrant.scroll(
            collection,
            offset=offset,
            limit=256,
            with_payload=["history_id", "user_id", "run_id", "agent_id"],
            with_vectors=False,
        )
        for point in points:
            payload = point.payload or {}
            session = payload.get("run_id")
            if (
                payload.get("history_id") != scope
                or payload.get("user_id") != scope
                or payload.get("agent_id") is not None
                or not isinstance(session, str)
                or session not in allowed_sessions
            ):
                raise ValueError(
                    "Baseline contains an out-of-scope Qdrant point"
                )
            live_records[str(point.id)] = session
        if offset is None:
            break

    if entity_collection is not None:
        _verify_entity_links(qdrant, entity_collection, scope, live_records)

    user = _escape_scope_value(scope)
    message_scopes = {
        f"run_id={_escape_scope_value(session)}&user_id={user}"
        for session in session_ids
    }
    # Mem0's history table has no scope columns. A missing native point or
    # deletion leaves no usable identity link within this supported baseline.
    with closing(
        sqlite3.connect(f"{history.as_uri()}?mode=ro", uri=True)
    ) as db:
        tables = {
            name
            for (name,) in db.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table'"
            )
        }
        if tables != {"history", "messages"}:
            raise ValueError("Baseline contains an unsupported SQLite schema")
        for (session_scope,) in db.execute(
            "SELECT DISTINCT session_scope FROM messages"
        ):
            if session_scope not in message_scopes:
                raise ValueError(
                    "Baseline contains an unapproved SQLite session"
                )
        for memory_id, event, is_deleted in db.execute(
            "SELECT DISTINCT memory_id, event, is_deleted FROM history"
        ):
            if (
                memory_id not in live_records
                or event not in ("ADD", "UPDATE")
                or is_deleted != 0
            ):
                raise ValueError("Baseline contains unverified SQLite history")

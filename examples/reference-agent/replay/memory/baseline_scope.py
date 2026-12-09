"""Check visible scope membership for the pinned Mem0 baseline stores."""

import sqlite3
from contextlib import closing
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import ExtendedPointId


def _escape_scope_value(value: str) -> str:
    """Encode delimiters using the Mem0 2.2.1 SQLite session format."""
    return value.replace("%", "%25").replace("&", "%26").replace("=", "%3D")


def verify_visible_scope(
    qdrant: QdrantClient,
    collection: str,
    history: Path,
    *,
    scope: str,
    session_ids: tuple[str, ...],
) -> None:
    """Reject visible native data outside one admitted Reference Target history.

    The trusted caller maintains quiescence and supplies stores created for
    exclusive authorized use. This checks the pinned schema's live, readable
    records. It provides neither authorization nor physical data scrubbing.
    """
    allowed_sessions = set(session_ids)
    live_records: set[str] = set()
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
            live_records.add(str(point.id))
        if offset is None:
            break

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

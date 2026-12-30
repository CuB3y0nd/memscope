"""Compare retained native and session state after exact dependency replay."""

import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from memscope_runner.fields import record
from qdrant_client.models import Record

_VOLATILE_NATIVE_FIELDS = frozenset({"created_at", "updated_at"})


def native_state(
    points: dict[str, Record], before_ids: set[str]
) -> dict[str, object]:
    """Match existing IDs and compare new points as a content multiset.

    Mem0 creates fresh IDs and timestamps on independent restores. Retain
    all other payload fields and vectors, and count duplicates separately.
    """
    logical = []
    for identity, point in points.items():
        physical = point.model_dump(mode="json", exclude_none=True)
        payload = record(physical["payload"])
        physical["payload"] = {
            key: value
            for key, value in payload.items()
            if key not in _VOLATILE_NATIVE_FIELDS
        }
        if identity not in before_ids:
            physical.pop("id")
        logical.append(json.dumps(physical, sort_keys=True, allow_nan=False))
    return {
        "count": len(points),
        "sha256": sha256("\n".join(sorted(logical)).encode()).hexdigest(),
    }


def session_state(path: Path, scope: str, session: str) -> str:
    """Compare the pinned SQLiteSession's ordered messages without row clocks."""
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        key = json.dumps((scope, session))
        rows = db.execute(
            "SELECT message_data FROM agent_messages WHERE session_id = ? ORDER BY id",
            (key,),
        ).fetchall()
    encoded = json.dumps(
        [json.loads(row[0]) for row in rows], sort_keys=True, allow_nan=False
    )
    return sha256(encoded.encode()).hexdigest()


def memory_history_state(
    path: Path,
    before_ids: set[str],
    *,
    replayed_input: tuple[str, str] | None = None,
) -> str:
    """Compare native history, pairing only the two observed task references."""
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        changes = [
            [identity if identity in before_ids else None, *content]
            for identity, *content in db.execute(
                "SELECT memory_id, old_memory, new_memory, event, is_deleted, actor_id, role FROM history ORDER BY rowid"
            )
        ]
        messages = db.execute(
            "SELECT session_scope, role, content, name FROM messages ORDER BY rowid"
        ).fetchall()
    if replayed_input is not None:
        replayed, original = replayed_input
        if any(
            name == original and name != replayed for _, _, _, name in messages
        ):
            raise ValueError(
                "Replay history retained the original task reference"
            )
        messages = [
            (scope, role, body, original if name == replayed else name)
            for scope, role, body, name in messages
        ]
    encoded = json.dumps([changes, messages], sort_keys=True, allow_nan=False)
    return sha256(encoded.encode()).hexdigest()

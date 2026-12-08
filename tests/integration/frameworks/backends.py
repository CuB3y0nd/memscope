"""Disposable Qdrant and SQLite stores for the SDK compatibility tests."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from qdrant_client import QdrantClient, models

type NativeCall = tuple[str, tuple[object, ...], dict[str, object]]


@dataclass(frozen=True)
class Notes:
    """Application operations and independent inspection of the native client."""

    save: Callable[[int, str], str]
    recall: Callable[[str], list[tuple[int, str]]]
    read_all: Callable[[], dict[int, str]]
    calls: Callable[[], tuple[NativeCall, ...]]
    read_count: Callable[[], int] | None = None


@contextmanager
def qdrant_notes(path: Path, *, reject: bool) -> Iterator[Notes]:
    """Use the actual Qdrant client with a disposable, disk-backed collection."""
    with closing(
        QdrantClient(path=str(path), force_disable_check_same_thread=True)
    ) as client:
        client.create_collection(
            "notes",
            vectors_config=models.VectorParams(
                size=1, distance=models.Distance.DOT
            ),
        )

        def save(note_id: int, body: str) -> str:
            point = models.PointStruct(
                id=note_id, vector=[1.0], payload={"text": body}
            )
            receipt = client.upsert(
                "absent" if reject else "notes", [point], wait=True
            )
            assert receipt.status == models.UpdateStatus.COMPLETED
            return body

        def read_all() -> dict[int, str]:
            rows, _ = client.scroll("notes", with_payload=True)
            return {
                int(row.id): str((row.payload or {})["text"]) for row in rows
            }

        def recall(query: str) -> list[tuple[int, str]]:
            rows = client.query_points(
                "notes",
                query=[1.0],
                query_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="text", match=models.MatchText(text=query)
                        )
                    ]
                ),
                with_payload=True,
            ).points
            return [
                (int(row.id), str((row.payload or {})["text"])) for row in rows
            ]

        with ExitStack() as stack:
            spies = {
                method: stack.enter_context(
                    patch.object(client, method, wraps=getattr(client, method))
                )
                for method in (
                    "upsert",
                    "query_points",
                    "retrieve",
                    "scroll",
                    "count",
                )
            }

            def calls() -> tuple[NativeCall, ...]:
                return tuple(
                    (method, item.args, dict(item.kwargs))
                    for method, spy in spies.items()
                    for item in spy.call_args_list
                )

            yield Notes(save, recall, read_all, calls)


@contextmanager
def sqlite_notes(path: Path, *, reject: bool) -> Iterator[Notes]:
    """Use a custom memory store with a real SQLite transaction."""
    path.mkdir()
    with closing(
        sqlite3.connect(path / "notes.sqlite", check_same_thread=False)
    ) as db:
        db.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL, "
            "recalls INTEGER NOT NULL DEFAULT 0)"
        )
        if reject:
            db.execute(
                "INSERT INTO notes (id, body) VALUES (7, 'Existing note.')"
            )
            db.commit()
        statements: list[str] = []
        db.set_trace_callback(statements.append)

        def save(note_id: int, body: str) -> str:
            with db:
                row = db.execute(
                    "INSERT INTO notes (id, body) VALUES (?, ?) RETURNING body",
                    (note_id, body),
                ).fetchone()
            assert row is not None and isinstance(row[0], str)
            return row[0]

        def read_all() -> dict[int, str]:
            return dict(db.execute("SELECT id, body FROM notes"))

        def recall(query: str) -> list[tuple[int, str]]:
            with db:
                return sorted(
                    (int(row[0]), str(row[1]))
                    for row in db.execute(
                        "UPDATE notes SET recalls = recalls + 1 "
                        "WHERE instr(body, ?) > 0 RETURNING id, body",
                        (query,),
                    )
                )

        def read_count() -> int:
            return int(
                db.execute(
                    "SELECT COALESCE(SUM(recalls), 0) FROM notes"
                ).fetchone()[0]
            )

        def calls() -> tuple[NativeCall, ...]:
            return tuple(("sql", (statement,), {}) for statement in statements)

        yield Notes(save, recall, read_all, calls, read_count)

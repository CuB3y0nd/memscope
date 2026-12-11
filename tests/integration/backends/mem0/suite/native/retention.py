"""Verify the scope and size of Mem0's native recent-message window."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from mem0.memory import storage  # type: ignore[import-untyped]  # Mem0 2.2.1 has no py.typed marker.


def verify_retention(scratch: Path) -> dict[str, object]:
    """Measure which messages survive writes and reopening of SQLite.

    Args:
        scratch: Private directory for the disposable SQLite history.

    Returns:
        The retained messages for each test scope.
    """
    history = scratch / "retention.sqlite"
    turns = [{"role": "user", "content": f"Turn {n}"} for n in range(1, 13)]
    contents = [turn["content"] for turn in turns]
    expected = contents[-10:]
    control = [{"role": "user", "content": "Other scope"}]
    start = datetime(2026, 1, 1, tzinfo=UTC)

    with closing(storage.SQLiteManager(str(history))) as store:
        store.save_messages(control, "other")
        with patch.object(storage, "datetime") as clock:
            clock.now.side_effect = [
                start + timedelta(seconds=n) for n in range(len(turns) + 1)
            ]
            for turn in turns:
                store.save_messages([turn], "separate")
            store.save_messages(turns, "batch")

        assert [
            row["content"] for row in store.get_last_messages("separate")
        ] == expected

    with closing(storage.SQLiteManager(str(history))) as store:
        # Read above the default limit to check that truncation persisted.
        separate = [
            row["content"]
            for row in store.get_last_messages("separate", limit=len(turns))
        ]
        assert separate == expected
        batch = [
            row["content"]
            for row in store.get_last_messages("batch", limit=len(turns))
        ]
        # Timestamp ties leave the choice and order of the retained turns open.
        assert len(batch) == len(set(batch)) == 10
        assert set(batch).issubset(contents)
        isolated = [row["content"] for row in store.get_last_messages("other")]
        assert isolated == [control[0]["content"]]
        assert store.get_last_messages("absent") == []

    return {
        "separate_writes": separate,
        "single_batch": batch,
        "batch_matches_latest_suffix": batch == expected,
        "other_scope": isolated,
        "absent_scope": [],
    }

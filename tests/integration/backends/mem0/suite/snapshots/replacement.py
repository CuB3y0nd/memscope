"""Qualify a single native content replacement in a quiescent Mem0 copy."""

import json
from dataclasses import dataclass
from hashlib import sha256

from qdrant_client.models import ExtendedPointId, Record
from replay.memory.native_collections import entity_collection_name
from replay.memory.store import Memory

from benchmarks.inputs.json_fields import items, record, text

_CONTENT_FIELDS = {"data", "hash", "text_lemmatized", "updated_at"}


@dataclass(frozen=True)
class Replacement:
    """Bind an approved body to one exact native identity and previous body."""

    native_id: str
    previous: str
    content: str

    def __post_init__(self) -> None:
        """Reject missing values and no-op replacements before execution."""
        if not all(
            value.strip()
            for value in (self.native_id, self.previous, self.content)
        ):
            raise ValueError(
                "A replacement requires an identity and both bodies"
            )
        if self.previous == self.content:
            raise ValueError(
                "A replacement must change the approved previous content"
            )

    def expected_after(self, inventory: dict[str, str]) -> dict[str, str]:
        """Require the precise prior body and preserve every unselected record."""
        if inventory.get(self.native_id) != self.previous:
            raise ValueError(
                "The exact record lacks the approved previous content"
            )
        return {**inventory, self.native_id: self.content}


def read_points(
    store: Memory, scope: str, *, with_vectors: bool = False
) -> dict[str, Record]:
    """Read the complete exclusive collection without invoking retrieval."""
    native = store.vector_store
    records: dict[str, Record] = {}
    offset: ExtendedPointId | None = None
    while True:
        page, offset = native.client.scroll(
            native.collection_name,
            offset=offset,
            limit=256,
            with_vectors=with_vectors,
        )
        for point in page:
            payload = record(point.payload)
            key = str(point.id)
            if (
                key in records
                or not isinstance(payload.get("data"), str)
                or payload.get("user_id") != scope
                or payload.get("history_id") != scope
            ):
                raise ValueError(
                    "The restored collection has an invalid point or scope"
                )
            records[key] = point
        if offset is None:
            if native.client.count(
                native.collection_name, exact=True
            ).count != len(records):
                raise ValueError(
                    "The complete restored point inventory could not be read"
                )
            return dict(sorted(records.items()))


def bodies(points: dict[str, Record]) -> dict[str, str]:
    """Project the ordered text collection provided to the state check."""
    return {
        key: text(record(point.payload)["data"])
        for key, point in points.items()
    }


def points_digest(points: dict[str, Record]) -> str:
    """Identify the complete primary record payloads and vectors for comparison."""
    physical = [point.model_dump(mode="json") for point in points.values()]
    encoded = json.dumps(physical, sort_keys=True, allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def replace_content(
    store: Memory,
    scope: str,
    before: dict[str, Record],
    replacement: Replacement,
) -> dict[str, Record]:
    """Call native update once and confirm the expected vector and SQLite effects.

    The caller owns the quiescent restore and has already verified the baseline.
    Reject this qualification when a separate entity index would also need proof.
    Any mismatch or exception stops the attempt before the task is submitted.
    """
    expected = replacement.expected_after(bodies(before))
    native_id = replacement.native_id
    native = store.vector_store
    entities = entity_collection_name(native.collection_name)
    if native.client.collection_exists(entities):
        raise ValueError(
            "This comparison does not qualify a separate entity index"
        )
    prior_history = {
        record(row)["id"]: record(row)
        for row in items(store.history(native_id))
    }
    store.update(native_id, text=replacement.content)
    after = read_points(store, scope, with_vectors=True)
    if bodies(after) != expected or any(
        point != after[key] for key, point in before.items() if key != native_id
    ):
        raise ValueError("The native replacement changed an unapproved record")
    for key in set(record(before[native_id].payload)) | set(
        record(after[native_id].payload)
    ):
        if key not in _CONTENT_FIELDS and record(before[native_id].payload).get(
            key
        ) != record(after[native_id].payload).get(key):
            raise ValueError(
                "The native replacement changed a protected attribute"
            )
    if not after[native_id].vector or native.client.collection_exists(entities):
        raise ValueError(
            "The native replacement has an unqualified index effect"
        )
    written = {
        record(row)["id"]: record(row)
        for row in items(store.history(native_id))
    }
    added = written.keys() - prior_history.keys()
    if len(added) != 1 or any(
        written.get(key) != row for key, row in prior_history.items()
    ):
        raise ValueError(
            "The native replacement did not preserve SQLite history"
        )
    (new_id,) = added
    row = written[new_id]
    if (row["event"], row["old_memory"], row["new_memory"]) != (
        "UPDATE",
        replacement.previous,
        replacement.content,
    ):
        raise ValueError("SQLite did not record the approved replacement")
    return after

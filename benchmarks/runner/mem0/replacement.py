"""Qualify exact native content replacements in an exclusive Mem0 scope."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import md5, sha256
from typing import cast

from benchmark_agent.memory.native_collections import entity_collection_name
from benchmark_agent.memory.store import Memory
from memscope_runner.fields import items, record, text
from qdrant_client.models import ExtendedPointId, Record

_CONTENT_FIELDS = {"data", "hash", "text_lemmatized", "updated_at"}
_MAX_COPY_REPLACEMENTS = 4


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


def require_fresh_dense_index(
    before: Record, after: Record, content: str
) -> None:
    """Check the updated Mem0 text metadata and dense-vector refresh.

    A sparse index needs independent encoder verification and is outside this
    native qualification. The changed dense vector is a storage check, not
    evidence that ranking or semantic retrieval improved.
    """
    payload = record(after.payload)
    if (
        payload.get("hash")
        != md5(content.encode(), usedforsecurity=False).hexdigest()
        or payload.get("text_lemmatized") != content
        or len(_dense_vector(before)) != len(_dense_vector(after))
        or before.vector == after.vector
    ):
        raise ValueError(
            "The native replacement did not refresh its content index"
        )


def _dense_vector(point: Record) -> list[float]:
    value: object = point.vector
    if isinstance(value, dict) and set(value) == {""}:
        value = value[""]
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(component, float) for component in value)
    ):
        raise ValueError("The comparison requires a dense-only native point")
    return cast("list[float]", value)


class PartialReplacement(ValueError):
    """Readback proves that physical state changed outside the qualified edit."""

    def __init__(self, detail: str, after: dict[str, Record]) -> None:
        """Preserve the actual readback digest for owner reconciliation."""
        super().__init__(detail)
        self.points_sha256 = points_digest(after)


def replace_content(
    store: Memory,
    scope: str,
    before: dict[str, Record],
    replacement: Replacement,
    *,
    before_update: Callable[[], None] | None = None,
) -> dict[str, Record]:
    """Call native update once and confirm the expected vector and SQLite effects.

    The caller owns the quiescent restore and has already verified the baseline.
    Recheck the complete point inventory at the write boundary. The caller must
    hold exclusive native access through the update. An owner can reject
    an expired authorization immediately before the only native write.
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
    _dense_vector(before[native_id])
    if read_points(store, scope, with_vectors=True) != before:
        raise ValueError(
            "The approved native point inventory changed before update"
        )
    if before_update is not None:
        before_update()
    store.update(native_id, text=replacement.content)
    after = read_points(store, scope, with_vectors=True)
    if after == before:
        raise ValueError(
            "No physical effect of the attempted native write was confirmed"
        )
    if bodies(after) != expected or any(
        point != after[key] for key, point in before.items() if key != native_id
    ):
        raise PartialReplacement(
            "The native replacement changed an unapproved record", after
        )

    def protected(point: Record) -> dict[str, object]:
        return {
            key: value
            for key, value in record(point.payload).items()
            if key not in _CONTENT_FIELDS
        }

    if protected(before[native_id]) != protected(after[native_id]):
        raise PartialReplacement(
            "The native replacement changed a protected attribute", after
        )
    try:
        require_fresh_dense_index(
            before[native_id], after[native_id], replacement.content
        )
    except ValueError as error:
        raise PartialReplacement(str(error), after) from error
    if native.client.collection_exists(entities):
        raise PartialReplacement(
            "The native replacement has an unqualified index effect", after
        )
    written = {
        record(row)["id"]: record(row)
        for row in items(store.history(native_id))
    }
    added = written.keys() - prior_history.keys()
    if len(added) != 1 or any(
        written.get(key) != row for key, row in prior_history.items()
    ):
        raise PartialReplacement(
            "The native replacement did not preserve SQLite history", after
        )
    (new_id,) = added
    row = written[new_id]
    if (row["event"], row["old_memory"], row["new_memory"]) != (
        "UPDATE",
        replacement.previous,
        replacement.content,
    ):
        raise PartialReplacement(
            "SQLite did not record the approved replacement", after
        )
    return after


def replace_on_copy(
    store: Memory,
    scope: str,
    before: dict[str, Record],
    replacements: tuple[Replacement, ...],
) -> dict[str, Record]:
    """Verify a bounded set of replacements on a disposable treatment copy.

    Check all selected native identities, bodies and supported vectors before
    the first write. Each update rechecks the live inventory and verifies its
    physical effects. An exception invalidates the entire copy and leaves any
    earlier updates in that copy for disposal by its owner.
    """
    if not 1 <= len(replacements) <= _MAX_COPY_REPLACEMENTS:
        raise ValueError("The copy requires one to four replacements")
    targets = {replacement.native_id for replacement in replacements}
    if len(targets) != len(replacements):
        raise ValueError("The copy requires distinct replacement targets")

    expected = bodies(before)
    for replacement in replacements:
        expected = replacement.expected_after(expected)
        _dense_vector(before[replacement.native_id])

    after = before
    for replacement in replacements:
        after = replace_content(store, scope, after, replacement)

    changed = {
        native_id
        for native_id, point in after.items()
        if before.get(native_id) != point
    }
    if bodies(after) != expected or changed != targets:
        raise PartialReplacement(
            "The copy does not match the expected replacement set", after
        )
    return after

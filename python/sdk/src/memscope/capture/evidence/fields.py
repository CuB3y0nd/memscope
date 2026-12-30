"""Validate and encode evidence fields at the capture boundary."""

import json
import re
import uuid
from datetime import datetime
from typing import TypeGuard

MAX_NATIVE_ID_BYTES = 128
MAX_MEMORY_TEXT_BYTES = 8192
MAX_RECALL_QUERY_BYTES = 4096
MAX_RECALL_HITS = 20

_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def native_timestamp(value: object) -> str | None:
    """Preserve the backend's timestamp when its UTC offset is explicit.

    Returns None for missing, naive, or malformed values. The caller can omit
    the field without substituting a different clock.
    """
    if (
        type(value) is not str
        or len(value) > 35
        or not _TIMESTAMP.fullmatch(value)
    ):
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def bounded_text(value: object, limit: int) -> TypeGuard[str]:
    """Check a nonempty, NUL-free string against the UTF-8 byte limit.

    Invalid or unencodable text returns False so the caller can report a gap.
    """
    if (
        type(value) is not str
        or not value
        or len(value) > limit
        or "\0" in value
    ):
        return False
    try:
        return len(value.encode()) <= limit
    except UnicodeEncodeError:
        return False


def event_id(value: object) -> TypeGuard[str]:
    """Check the canonical spelling of a source-local UUID."""
    if type(value) is not str or len(value) != 36:
        return False
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def task_input_name(source: str, event: str, pointer: str) -> str:
    """Encode the exact task input cited by a Mem0 history row."""
    return "memscope:" + json.dumps(
        [source, event, pointer], ensure_ascii=False, separators=(",", ":")
    )


def _position(value: object) -> TypeGuard[str]:
    """Accept exactly the decimal spelling of an unsigned 64-bit position."""
    return (
        type(value) is str
        and 1 <= len(value) <= 20
        and value.isascii()
        and value.isdecimal()
        and (value == "0" or value[0] != "0")
        and int(value) < 1 << 64
    )


def native_revision(value: object, *, write: bool = False) -> bool:
    """Validate a receipt and any write-only evidence."""
    if type(value) is not dict:
        return False
    position = value.get("position")
    if (
        not bounded_text(value.get("native_scope"), 128)
        or not event_id(value.get("scope_lifecycle"))
        or not _position(position)
    ):
        return False
    extra = set(value).difference(
        {"native_scope", "scope_lifecycle", "position"}
    )
    if not extra:
        return True
    if not write or not extra <= {"update", "previous", "user_scope"}:
        return False
    if "update" in extra and type(value.get("update")) is not bool:
        return False
    if "user_scope" in extra and not bounded_text(
        value.get("user_scope"), MAX_NATIVE_ID_BYTES
    ):
        return False
    if "previous" not in extra:
        return True
    previous = value.get("previous")
    if type(previous) is not dict or value.get("update") is False:
        return False
    earlier = previous.get("position")
    return (
        len(previous) == 3
        and event_id(previous.get("event_id"))
        and _position(earlier)
        and int(earlier) < int(position)
        and bounded_text(previous.get("text"), MAX_MEMORY_TEXT_BYTES)
    )

"""Validate observed fields against the Journal admission limits."""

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

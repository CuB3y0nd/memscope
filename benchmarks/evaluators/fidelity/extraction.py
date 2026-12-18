"""Validate the raw JSON shape requested by the pinned Mem0 extraction prompt."""

import json


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Extraction JSON repeats an object field")
    return fields


def extraction_count(content: str) -> int | None:
    """Check the raw extraction response against the pinned output shape.

    Returns the count for a valid envelope, including zero for an empty memory
    list. Invalid JSON, duplicate fields, and malformed records return None.
    The count measures format compliance.
    """
    texts = extraction_texts(content)
    return len(texts) if texts is not None else None


def extraction_texts(content: str) -> tuple[str, ...] | None:
    """Return record texts in response order when the entire reply is valid.

    A returned index is also the record's declared ID in the pinned format.
    Preserve the exact text so reviewers can compare it with a confirmed write.
    """
    try:
        envelope = json.loads(content, object_pairs_hook=_unique_fields)
    except ValueError, RecursionError:
        return None
    if not isinstance(envelope, dict) or set(envelope) != {"memory"}:
        return None
    memories = envelope["memory"]
    if not isinstance(memories, list):
        return None
    required = {"id", "text", "attributed_to"}
    texts: list[str] = []
    for index, memory in enumerate(memories):
        if (
            not isinstance(memory, dict)
            or memory.keys() - {"linked_memory_ids"} != required
        ):
            return None
        if memory["id"] != str(index) or memory["attributed_to"] not in (
            "user",
            "assistant",
        ):
            return None
        if not isinstance(memory["text"], str) or not memory["text"].strip():
            return None
        links = memory.get("linked_memory_ids", [])
        if not isinstance(links, list) or any(
            not isinstance(link, str) for link in links
        ):
            return None
        texts.append(memory["text"])
    return tuple(texts)

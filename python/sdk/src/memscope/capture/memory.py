"""Validate memory observations at existing operation boundaries.

These helpers serialize facts already available to an adapter. A backend
call or an interpretation of the text would change what is being observed.
"""

import json

from memscope.capture.collector import Collector
from memscope.capture.evidence.content import CHUNK_BYTES, FrozenContent
from memscope.capture.evidence.fields import (
    MAX_MEMORY_TEXT_BYTES,
    MAX_NATIVE_ID_BYTES,
    MAX_RECALL_HITS,
    MAX_RECALL_QUERY_BYTES,
    bounded_text,
    event_id,
    native_revision,
    native_timestamp,
)
from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    NativeWrite,
    OperationStatus,
    RecallHit,
    valid_capture,
)


def record_write(
    collector: Collector,
    native_id: str,
    text: str,
    *,
    session_id: str | None = None,
    run_id: str | None = None,
    created_at: object = None,
    updated_at: object = None,
    operation_id: str,
    native_write: NativeWrite | None = None,
    extraction_event_id: str | None = None,
) -> str | None:
    """Capture one native write once its commit is confirmed.

    Args:
        collector: Bounded producer for the registered memory source.
        native_id: Identity assigned by the memory backend.
        text: Exact captured content, at most 8192 UTF-8 bytes.
        session_id: Session associated with the write, when known.
        run_id: Task propagated at the existing mutation boundary.
        created_at: Backend-reported creation time. A missing or invalid
            timestamp is omitted.
        updated_at: Backend-reported modification time, with the same
            requirements as created_at.
        operation_id: UUID of the observed operation that produced this
            write, independent of session availability.
        native_write: Commit evidence within an authorized isolated scope.
            The registration must match the actual storage incarnation.
        extraction_event_id: Direct extraction observed by a qualified
            native write pipeline using the same source and session.

    Returns:
        The queued event ID, or None when validation or enqueueing fails.
    """
    if (
        not bounded_text(native_id, MAX_NATIVE_ID_BYTES)
        or not bounded_text(text, MAX_MEMORY_TEXT_BYTES)
        or (session_id is not None and not bounded_text(session_id, 128))
        or not event_id(operation_id)
        or (
            native_write is not None
            and not native_revision(native_write, write=True)
        )
        or (
            extraction_event_id is not None
            and (not event_id(extraction_event_id) or session_id is None)
        )
    ):
        collector.record_gap(session_id=session_id, run_id=run_id)
        return None
    payload: dict[str, object] = {
        "kind": "mutation",
        "change": "write",
        "native_id": native_id,
        "text": text,
    }
    times: dict[str, str] = {}
    for name, value in (
        ("created_at", created_at),
        ("updated_at", updated_at),
    ):
        if (timestamp := native_timestamp(value)) is not None:
            times[name] = timestamp
    if times:
        payload["native_times"] = times
    if native_write is not None:
        payload["native_write"] = native_write
    if extraction_event_id is not None:
        payload["extraction_event_id"] = extraction_event_id
    return collector.offer(
        payload, session_id, operation_id=operation_id, run_id=run_id
    )


def record_extraction(
    collector: Collector,
    *,
    operation_id: str,
    session_id: str,
    run_id: str | None = None,
    status: OperationStatus,
    inputs: ExtractionInputs,
    output: CapturedText,
    request: CapturedText | None = None,
) -> str | None:
    """Capture an observed extraction at its return or failure boundary.

    Args:
        collector: Bounded producer for the registered memory source.
        operation_id: UUID assigned to this native extraction.
        session_id: Session whose messages the backend processed.
        run_id: Task propagated at the existing extraction boundary.
        status: Whether the call returned, failed, or was cancelled.
        inputs: Observed new messages, recent messages, and
            existing memory passed to the extraction.
        output: Captured result fragment or a missing-text status. A failed
            or cancelled call requires a missing-text status.
        request: Exact provider request when the adapter verified capture.
            The request is retained in the operation's own content slots.

    Returns:
        The queued extraction event ID, or None if the evidence could not
        be admitted. Confirmed writes use their own events.
    """
    if (
        not event_id(operation_id)
        or not bounded_text(session_id, 128)
        or status not in ("returned", "failed", "cancelled")
        or (
            status != "returned"
            and output.get("status") in ("available", "truncated")
        )
        or set(inputs) - {"recent_message_sources"}
        != {"new_messages", "recent_messages", "existing_memories"}
        or (request is not None and not valid_capture(request))
        or not all(
            valid_capture(fragment)
            for fragment in (
                inputs["new_messages"],
                inputs["recent_messages"],
                inputs["existing_memories"],
                output,
            )
        )
    ):
        collector.record_gap(session_id=session_id, run_id=run_id)
        return None
    attachments: dict[str, FrozenContent] = {}
    remaining = collector.content_budget

    def capture(field: str, fragment: CapturedText) -> CapturedText:
        """Choose inline or attached storage for this observed fragment."""
        nonlocal remaining
        text = fragment.get("text")
        if type(text) is not str:
            return fragment
        try:
            if (
                len(text) <= 4096
                and "\0" not in text
                and len(text.encode()) <= 4096
                and len(json.dumps(text, ensure_ascii=False).encode())
                <= CHUNK_BYTES
            ):
                return fragment
            frozen = FrozenContent.text(text, remaining)
        except UnicodeEncodeError:
            return {"status": "unavailable"}
        if not frozen.body:
            return {"status": "truncated", "text": ""}
        remaining -= len(frozen.body)
        attachments[field] = FrozenContent(
            frozen.body,
            frozen.complete and fragment["status"] == "available",
        )
        return {"status": "not_captured"}

    # Give the exact source evidence the budget before optional previews.
    request_capture = capture("model_request", request) if request else None
    captured: ExtractionInputs = {
        "new_messages": capture(
            "extraction_new_messages", inputs["new_messages"]
        ),
        "recent_messages": capture(
            "extraction_recent_messages", inputs["recent_messages"]
        ),
        "existing_memories": capture(
            "extraction_existing_memories", inputs["existing_memories"]
        ),
    }
    if request_capture is not None:
        captured["request"] = request_capture
    if sources := inputs.get("recent_message_sources"):
        captured["recent_message_sources"] = sources
    response = capture("extraction_response", output)
    return collector.offer(
        {
            "kind": "operation",
            "name": "extract",
            "status": status,
            "inputs": captured,
            "output": response,
        },
        session_id,
        operation_id=operation_id,
        run_id=run_id,
        content=attachments,
    )


def record_deletion(
    collector: Collector,
    native_id: str,
    *,
    operation_id: str,
    session_id: str | None = None,
    run_id: str | None = None,
) -> str | None:
    """Capture a confirmed deletion of one native record.

    Args:
        collector: Bounded producer for the registered memory source.
        native_id: Identity of the record that the backend deleted.
        operation_id: ID of the original native call.
        session_id: Session associated with the deletion, if available.
        run_id: Task propagated at the existing deletion boundary.

    Returns:
        The queued event ID, or None on validation or enqueueing failure.
        The Journal uses the native identity to find its retained history.
    """
    if (
        not event_id(operation_id)
        or not bounded_text(native_id, MAX_NATIVE_ID_BYTES)
        or (session_id is not None and not bounded_text(session_id, 128))
    ):
        collector.record_gap(session_id=session_id, run_id=run_id)
        return None
    return collector.offer(
        {
            "kind": "mutation",
            "change": "delete",
            "native_id": native_id,
            "text": None,
        },
        session_id,
        operation_id=operation_id,
        run_id=run_id,
    )


def record_recall(
    collector: Collector,
    query: str,
    hits: list[RecallHit] | tuple[RecallHit, ...],
    *,
    operation_id: str,
    session_id: str | None = None,
    run_id: str | None = None,
) -> str | None:
    """Capture the original native recall positions, including duplicates.

    Args:
        collector: Bounded producer for the registered memory source.
        query: Actual materialized search input, up to 4096 UTF-8 bytes.
        hits: Up to 20 returned hits in native order. Include a revision
            only when the original search provided qualified evidence.
        operation_id: Source-local UUID assigned to this actual search.
        session_id: Session associated with the search, when known.
        run_id: Trusted task UUID when the search belonged to a run.

    Returns:
        The queued event ID for linking the actual context, or None if the
        evidence could not be admitted.
    """
    if (
        not event_id(operation_id)
        or not bounded_text(query, MAX_RECALL_QUERY_BYTES)
        or (session_id is not None and not bounded_text(session_id, 128))
        or (run_id is not None and not event_id(run_id))
        or (type(hits) is not list and type(hits) is not tuple)
        or len(hits) > MAX_RECALL_HITS
    ):
        collector.record_gap(session_id=session_id, run_id=run_id)
        return None
    captured: list[RecallHit] = []
    for hit in hits:
        if type(hit) is not dict or set(hit) != {
            "native_id",
            "text",
            "native_revision",
        }:
            collector.record_gap(session_id=session_id, run_id=run_id)
            return None
        native_id = hit.get("native_id")
        text = hit.get("text")
        revision = hit.get("native_revision")
        if (
            native_id is None
            or not bounded_text(native_id, MAX_NATIVE_ID_BYTES)
            or text is None
            or not bounded_text(text, MAX_MEMORY_TEXT_BYTES)
            or (revision is not None and not native_revision(revision))
        ):
            collector.record_gap(session_id=session_id, run_id=run_id)
            return None
        captured.append(
            {
                "native_id": native_id,
                "text": text,
                "native_revision": revision,
            }
        )
    payload: dict[str, object] = {
        "kind": "retrieval",
        "query": query,
        "hits": captured,
    }
    return collector.offer(
        payload, session_id, operation_id=operation_id, run_id=run_id
    )

"""Verify resolved source-integrity checks against a saved Journal boundary."""

from collections.abc import Iterable

from benchmarks.inputs.json_fields import items, record, text


def _position(value: object) -> int:
    """Read a canonical Journal position or producer sequence."""
    spelling = text(value)
    position = int(spelling)
    if position < 0 or spelling != str(position):
        raise ValueError("Expected a canonical nonnegative position")
    return position


def _verify_capture(
    extraction: dict[str, object], payload: dict[str, object]
) -> None:
    """Require the complete request on the exact returned extraction."""
    if (payload["kind"], payload.get("name"), payload.get("status")) != (
        "operation",
        "extract",
        "returned",
    ):
        raise ValueError("The verified source must be a returned extraction")
    capture = record(record(payload["inputs"])["request"])
    if capture["status"] == "not_captured":
        attachments = record(extraction.get("content_evidence", {}))
        capture = record(attachments.get("model_request", {}))
    if capture.get("status") != "available" or not text(capture["text"]):
        raise ValueError("The extraction request is unavailable or incomplete")


def verify_source_checks(
    journal: dict[str, object], checks: Iterable[dict[str, object]]
) -> None:
    """Match supplied check rows to their immutable writes and direct inputs.

    Pending checks require an exact claim and a complete request capture from
    the same native extraction. Core owns the extraction premise projection.
    Evaluated checks only require the matching write and evidence boundary.
    Use retained check and Journal artifacts from the same replay. Journal
    order is a knowledge boundary and producer order is a source link.

    Raises:
        KeyError: A required field is absent.
        ValueError: A referenced event is absent or disagrees with the check.
    """
    through = _position(journal["through"])
    events: dict[tuple[str, str], dict[str, object]] = {}
    for event in map(record, items(journal["events"])):
        observation = record(event["observation"])
        ref = text(event["source_id"]), text(observation["event_id"])
        if ref in events or _position(event["position"]) > through:
            raise ValueError(
                "Journal events disagree with their fixed boundary"
            )
        events[ref] = event

    subjects: set[tuple[str, str]] = set()
    captured_extractions: set[tuple[str, str]] = set()
    for row in checks:
        subject = record(row["subject"])
        ref = text(subject["source_id"]), text(subject["event_id"])
        write_row = events.get(ref)
        if write_row is None:
            raise ValueError("The committed write is missing from the Journal")
        write = record(write_row["observation"])
        payload = record(write["payload"])
        check = record(row["check"])
        check_through = _position(check["through"])
        if (
            ref in subjects
            or check["subject"] != subject
            or row["position"] != write_row["position"]
            or not _position(write_row["position"]) <= check_through <= through
            or (payload["kind"], payload.get("change")) != ("mutation", "write")
            or payload.get("extraction_event_id") != row["extraction_event_id"]
        ):
            raise ValueError("A check does not match its committed write")
        subjects.add(ref)
        if row["status"] == "evaluated":
            if check["rule_name"] != "source_integrity" or check[
                "outcome"
            ] not in (
                "satisfied",
                "violated",
                "inconclusive",
                "not_applicable",
            ):
                raise ValueError("Expected an evaluated source-integrity check")
            continue
        if row["status"] != "pending" or check["data"] is not None:
            raise ValueError("Expected a direct source-integrity check")
        [request] = map(record, items(check["requests"]))
        if request["kind"] != "entails" or text(request["claim"]) != text(
            payload["text"]
        ):
            raise ValueError(
                "The pending claim does not match its committed text"
            )

        source_ref = ref[0], text(payload["extraction_event_id"])
        extraction = events.get(source_ref)
        if extraction is None:
            raise ValueError(
                "The direct extraction is missing from the Journal"
            )
        origin = record(extraction["observation"])
        if (
            _position(extraction["position"]) > check_through
            or _position(origin["sequence"]) >= _position(write["sequence"])
            or origin.get("run_id") != write.get("run_id")
            or any(
                not text(origin[key]) or origin[key] != write[key]
                for key in (
                    "operation_id",
                    "session_id",
                    "producer_id",
                    "producer_epoch",
                )
            )
        ):
            raise ValueError(
                "A check's extraction does not match its native call"
            )
        if source_ref not in captured_extractions:
            _verify_capture(extraction, record(origin["payload"]))
            captured_extractions.add(source_ref)

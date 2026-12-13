"""Correlate the qualified Target's terminal frames to the actual workload."""

import json

from replay.protocol import MAX_FRAME_BYTES

MAX_COMPLETION_BYTES = 8192


def _unique_fields(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("Repeated response field")
    return fields


def _reject_constant(value: str) -> object:
    raise ValueError(f"Unexpected JSON constant {value}")


def decode_object(data: bytes) -> dict[str, object]:
    """Decode a JSON object without dropping duplicate keys or coercing constants."""
    value = json.loads(
        data.decode("utf-8"),
        object_pairs_hook=_unique_fields,
        parse_constant=_reject_constant,
    )
    if not isinstance(value, dict):
        raise ValueError("Expected one JSON object")
    return value


def split_capture_completion(
    output: bytes,
) -> tuple[bytes, dict[str, object]]:
    """Separate the local supervisor's bounded ending from application replies."""
    if not output.endswith(b"\n"):
        raise ValueError("The supervisor did not terminate its capture report")
    replies, separator, ending = output[:-1].rpartition(b"\n")
    if not separator or len(ending) + 1 > MAX_COMPLETION_BYTES:
        raise ValueError("The supervisor did not send a bounded capture report")
    frame = decode_object(ending)
    if frame.keys() != {"capture_completion"} or not isinstance(
        frame["capture_completion"], dict
    ):
        raise ValueError("Invalid supervisor capture report")
    return replies + b"\n", frame["capture_completion"]


def correlate(
    output: bytes, expected: tuple[str, ...]
) -> tuple[dict[str, object], ...]:
    """Return results in request order, or reject ambiguous observations.

    A failed or malformed response cannot prove successful execution. The
    caller discards the attempt and must never resend the original requests
    in that environment. This qualification accepts only terminal successes.
    """
    if not expected or len(set(expected)) != len(expected):
        raise ValueError("Expected unique request identities")
    lines = output.split(b"\n")
    if len(lines) != len(expected) + 1 or lines.pop() != b"":
        raise ValueError("Missing, extra or unterminated response")
    results: list[dict[str, object]] = []
    for line, request_id in zip(lines, expected, strict=True):
        if len(line) + 1 > MAX_FRAME_BYTES:
            raise ValueError("Response exceeds the Target frame limit")
        response = decode_object(line)
        if (
            response.keys() != {"request_id", "status", "result"}
            or response["request_id"] != request_id
            or response["status"] != "completed"
            or not isinstance(response["result"], dict)
        ):
            raise ValueError("Response could not be associated with its task")
        results.append(response["result"])
    return tuple(results)

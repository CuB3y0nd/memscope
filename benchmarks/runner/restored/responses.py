"""Correlate the qualified Target's terminal frames to the actual workload."""

import json
import os
import select
from time import monotonic
from typing import IO

from benchmark_agent.profile import (
    ANSWER_TIMEOUT_SECONDS,
    EMBEDDING_TIMEOUT_SECONDS,
)
from benchmark_agent.protocol import MAX_FRAME_BYTES, AnswerLimitExceeded

MAX_COMPLETION_BYTES = 8192
# Each task may spend its full recall and answer budgets.
LIVE_TASK_SECONDS = ANSWER_TIMEOUT_SECONDS + EMBEDDING_TIMEOUT_SECONDS
# Allow the guest to flush bounded evidence after its last reply.
CAPTURE_DRAIN_SECONDS = 10


def read_frame(
    stream: IO[bytes], *, timeout: float, limit: int = MAX_FRAME_BYTES
) -> bytes:
    """Read one complete newline-terminated response on a request/ack pipe.

    A first byte must not defeat the deadline. No later request may be
    in flight while reading this frame, including the supervisor handshake.
    The limit includes the delimiter. Use this reader before any buffered
    read on the stream.
    """
    end = monotonic() + timeout
    frame = bytearray()
    while len(frame) < limit:
        remaining = end - monotonic()
        if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
            raise TimeoutError(
                "The application did not finish its response in time"
            )
        chunk = os.read(stream.fileno(), min(65536, limit - len(frame)))
        if not chunk:
            raise ValueError(
                "The application ended with an incomplete response"
            )
        frame.extend(chunk)
        if b"\n" in chunk:
            if not frame.endswith(b"\n") or frame.count(b"\n") != 1:
                raise ValueError(
                    "Unexpected response bytes after the current message"
                )
            return bytes(frame)
    raise ValueError("Response exceeds the frame budget")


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
    task_count: int,
) -> tuple[bytes, dict[str, object]]:
    """Keep business replies available when capture reporting fails."""
    frames = output.split(b"\n", task_count)
    missing: dict[str, object] = {"reports": {}, "issue": "missing_frame"}
    if len(frames) != task_count + 1:
        return output, missing
    ending = frames.pop()
    replies = b"\n".join(frames) + b"\n"
    if not ending:
        return replies, missing
    invalid: dict[str, object] = {"reports": {}, "issue": "invalid_frame"}
    if not ending.endswith(b"\n") or len(ending) > MAX_COMPLETION_BYTES:
        return replies, invalid
    try:
        first_line = ending.split(b"\n", 1)[0]
        frame = decode_object(first_line)
    except ValueError:
        return replies, invalid
    if "request_id" in frame:
        return output, invalid
    if len(first_line) + 1 != len(ending):
        return replies, invalid
    completion = frame.get("capture_completion")
    if frame.keys() != {"capture_completion"} or not isinstance(
        completion, dict
    ):
        return replies, invalid
    reports, issue = completion.get("reports"), completion.get("issue")
    if (
        completion.keys() != {"reports", "issue"}
        or issue not in (None, "missing_frame", "invalid_frame")
        or not isinstance(reports, dict)
        or any(
            value is not None and not isinstance(value, dict)
            for value in reports.values()
        )
    ):
        return replies, invalid
    return replies, completion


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
            response.keys() == {"request_id", "status", "error"}
            and response["request_id"] == request_id
            and response["status"] == "failed"
            and isinstance(response["error"], str)
        ):
            if response["error"] == AnswerLimitExceeded.code:
                raise AnswerLimitExceeded(
                    "The local model reached its reply limit."
                )
            raise ValueError("The application reported a failed task")
        if (
            response.keys() != {"request_id", "status", "result"}
            or response["request_id"] != request_id
            or response["status"] != "completed"
            or not isinstance(response["result"], dict)
        ):
            raise ValueError("Response could not be associated with its task")
        results.append(response["result"])
    return tuple(results)

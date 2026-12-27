"""Serve the Benchmark Agent's bounded JSON Lines application entry."""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import BinaryIO, Literal, TextIO

from benchmark_agent.memory.context import RecallPolicy

_LOG = logging.getLogger(__name__)
_ID = re.compile(r"[A-Za-z0-9_.-]{1,96}")
MAX_FRAME_BYTES = 1024 * 1024  # Transport frame, including its newline.
_MAX_REQUESTS = 1024
_REQUIRED = frozenset({"request_id", "operation", "history_id", "session_id"})


class AnswerLimitExceeded(ValueError):
    """The application stopped at its output limit without a complete reply."""

    code = "answer_limit_exceeded"


class RequestError(ValueError):
    """A frame violates the normal, finite Target request contract."""


@dataclass(frozen=True)
class Message:
    """One original text message supplied for ingestion."""

    role: Literal["user", "assistant"]
    content: str
    original_time: str | None
    speaker: str | None


@dataclass(frozen=True)
class RequestScope:
    """Real transport identity and scope that the Target actually uses."""

    request_id: str
    history_id: str
    session_id: str
    reference_date: date | None


@dataclass(frozen=True)
class IngestRequest(RequestScope):
    """An ordered batch of original messages at one explicit date boundary."""

    messages: tuple[Message, ...]


@dataclass(frozen=True)
class TaskRequest(RequestScope):
    """A real question and its original request for authorized capture."""

    task_id: str
    question: str
    frame: dict[str, object] = field(repr=False)
    recall: RecallPolicy = RecallPolicy()
    remember_input: bool = False
    memory_optional: bool = False

    @property
    def requires_recall(self) -> bool:
        """Self-contained requests can answer without supplementary recall."""
        return not (self.remember_input or self.memory_optional)

    @property
    def model_question(self) -> str:
        """Render the business date exactly as the ordinary Target submits it."""
        if self.reference_date is None:
            return self.question
        return f"Business reference date: {self.reference_date.isoformat()}\n{self.question}"


type Request = IngestRequest | TaskRequest


def serve(
    source: BinaryIO,
    output: TextIO,
    handle: Callable[[Request], dict[str, object]],
) -> int:
    """Dispatch a finite ordered attempt over its existing application entry.

    Retain the application's native state across lines. A malformed, repeated
    or failed request ends the attempt, since the caller cannot infer whether
    any business effects preceded a failure. Never replay the input.

    Args:
        source: UTF-8 JSON Lines input, one object per bounded frame.
        output: Dedicated response stream. Logs go to standard error.
        handle: The actual application using the same native store each time.

    Returns:
        Zero after a clean input end, or one after the first failed frame.
    """
    seen: set[str] = set()
    while line := source.readline(MAX_FRAME_BYTES + 1):
        request_id = None
        try:
            frame = _frame(line)
            request_id = read_request_id(frame)
            if request_id in seen:
                raise RequestError(
                    "Request ID was already used in this process"
                )
            if len(seen) == _MAX_REQUESTS:
                raise RequestError(
                    "Request count exceeded the application limit"
                )
            request = parse_request(frame, request_id)
            seen.add(request_id)
        except RequestError as error:
            if request_id is None:
                _LOG.error("%s", error)
            else:
                _reply(output, request_id, "failed", "error", str(error))
            return 1
        try:
            result = handle(request)
        except Exception as error:
            _LOG.error(
                "Request %s failed (%s)", request_id, type(error).__name__
            )
            _reply(
                output,
                request_id,
                "failed",
                "error",
                AnswerLimitExceeded.code
                if isinstance(error, AnswerLimitExceeded)
                else f"Application operation failed ({type(error).__name__})",
            )
            return 1
        _reply(output, request_id, "completed", "result", result)
    return 0


def _reply(
    output: TextIO, request_id: str, status: str, field: str, value: object
) -> None:
    """Flush one response before reading the next request."""
    output.write(
        json.dumps(
            {"request_id": request_id, "status": status, field: value},
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    output.flush()


def _frame(line: bytes) -> dict[str, object]:
    """Decode one complete UTF-8 object without ambiguous field names."""
    if len(line) > MAX_FRAME_BYTES or not line.endswith(b"\n"):
        raise RequestError("Expected a complete bounded JSON line")
    try:
        frame: object = json.loads(
            line.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_constant,
        )
    except (ValueError, RecursionError) as error:
        raise RequestError(
            "Expected an unambiguous UTF-8 JSON object"
        ) from error
    if not isinstance(frame, dict):
        raise RequestError("Expected a JSON object for each request")
    return frame


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate fields so the correlation value has one meaning."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise RequestError("Repeated field")
    return result


def _constant(_text: str) -> object:
    """Reject the nonstandard JSON constants accepted by Python by default."""
    raise RequestError("Nonfinite JSON value")


def read_request_id(frame: dict[str, object]) -> str:
    """Read the bounded opaque value echoed to this attempt's caller."""
    value = frame.get("request_id")
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise RequestError("Expected an opaque request ID")
    return value


def parse_request(frame: dict[str, object], request_id: str) -> Request:
    """Validate the actual operation before handing it to native code."""
    operation = frame.get("operation")
    if operation == "ingest":
        required = _REQUIRED | {"messages"}
    elif operation == "task":
        required = _REQUIRED | {"task_id", "question"}
    else:
        raise RequestError("Expected an ingest or task operation")
    if not required <= frame.keys() or frame.keys() - (
        required
        | {"reference_date"}
        | (
            {"recall", "remember_input", "memory_optional"}
            if operation == "task"
            else set()
        )
    ):
        raise RequestError(f"Unexpected fields for {operation} request")
    history_id = _text(frame["history_id"], "history_id", 128)
    session_id = _text(frame["session_id"], "session_id", 128)
    reference_date = (
        _date(frame["reference_date"]) if "reference_date" in frame else None
    )
    if operation == "task":
        remember = frame.get("remember_input", False)
        if not isinstance(remember, bool):
            raise RequestError("Expected a boolean remember_input")
        optional = frame.get("memory_optional", False)
        if not isinstance(optional, bool):
            raise RequestError("Expected a boolean memory_optional")
        return TaskRequest(
            request_id,
            history_id,
            session_id,
            reference_date,
            _text(frame["task_id"], "task_id", 256),
            _text(frame["question"], "question", 16384),
            frame,
            RecallPolicy.parse(frame.get("recall", {})),
            remember,
            optional,
        )
    items = frame["messages"]
    if not isinstance(items, list) or len(items) < 1:
        raise RequestError("Expected at least one original message")
    return IngestRequest(
        request_id,
        history_id,
        session_id,
        reference_date,
        tuple(map(_message, items)),
    )


def _date(value: object) -> date:
    """Retain date precision without inventing a timezone or midnight instant."""
    day = _text(value, "reference_date", 10)
    try:
        result = date.fromisoformat(day)
    except ValueError as error:
        raise RequestError("Expected a calendar reference_date") from error
    if result.isoformat() != day:
        raise RequestError("Expected reference_date in YYYY-MM-DD format")
    return result


def _message(raw: object) -> Message:
    """Read a text message with the original role and optional source metadata."""
    if (
        not isinstance(raw, dict)
        or not {"role", "content"} <= raw.keys()
        or raw.keys()
        - {
            "role",
            "content",
            "original_time",
            "speaker",
        }
    ):
        raise RequestError("Unexpected message fields")
    role = raw["role"]
    if role not in ("user", "assistant"):
        raise RequestError("Expected an original user or assistant role")
    return Message(
        role,
        _text(raw["content"], "content", MAX_FRAME_BYTES),
        _text(raw["original_time"], "original_time", 256)
        if raw.get("original_time") is not None
        else None,
        _text(raw["speaker"], "speaker", 256)
        if raw.get("speaker") is not None
        else None,
    )


def _text(value: object, field_name: str, limit: int) -> str:
    """Require bounded text without Unicode surrogates or NUL characters."""
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= limit
        or "\x00" in value
        or re.search(r"[\ud800-\udfff]", value)
    ):
        raise RequestError(f"Expected bounded text in {field_name}")
    return value

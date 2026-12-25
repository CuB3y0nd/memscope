"""Feed a prepared historical workload to the Benchmark Agent."""

import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

from memscope_runner.fields import record

from benchmarks.inputs.prepared import read_prepared
from benchmarks.inputs.schema import (
    History,
    Message,
    TaskInput,
    ingestion_batches,
    source_datetime,
)

_MAX_FRAME = 1024 * 1024
_MAX_REQUESTS = 1024


def _date(value: str | None) -> str | None:
    """Return the source calendar date without changing its time zone."""
    return (
        source_datetime(value).date().isoformat() if value is not None else None
    )


def _message(message: Message) -> dict[str, object]:
    """Pass through original text, role, and available time and speaker."""
    result: dict[str, object] = {
        "role": message.original_role,
        "content": message.content,
    }
    if message.original_time is not None:
        result["original_time"] = message.original_time
    if message.speaker is not None:
        result["speaker"] = message.speaker
    return result


def ingestion_requests(history: History) -> Iterator[dict[str, object]]:
    """Supply identical ordered application frames to replay and native controls."""
    for session in history.sessions:
        for day, messages in ingestion_batches(session):
            frame: dict[str, object] = {
                "request_id": str(uuid4()),
                "operation": "ingest",
                "history_id": history.history_id,
                "session_id": session.session_id,
                "messages": [_message(message) for message in messages],
            }
            if day is not None:
                frame["reference_date"] = day
            yield frame


def requests(
    path: Path, recall: dict[str, object] | None = None
) -> Iterator[dict[str, object]]:
    """Build finite session input and the task, if the workload requests one.

    Preserve one native add per source session unless consecutive messages
    require distinct reference dates. Extend the same native session across
    those batches so the original order remains visible to the application.
    """
    history, task = read_prepared(path)
    yield from ingestion_requests(history)
    if task is None:
        return
    yield task_request(task, recall)


def task_request(
    task: TaskInput, recall: dict[str, object] | None = None
) -> dict[str, object]:
    """Build the ordinary independent benchmark task at its source date."""
    frame: dict[str, object] = {
        "request_id": str(uuid4()),
        "operation": "task",
        "history_id": task.history_id,
        "session_id": str(uuid4()),
        "task_id": task.task_id,
        "question": task.question,
    }
    if recall is not None:
        frame["recall"] = recall
    if day := _date(task.original_time):
        frame["reference_date"] = day
    return frame


def write_requests(path: Path, recall: dict[str, object] | None = None) -> None:
    """Write bounded frames for the trusted launcher to stream on stdin."""
    for count, frame in enumerate(requests(path, recall), start=1):
        if count > _MAX_REQUESTS:
            raise ValueError(
                "Prepared workload exceeds the Target request limit"
            )
        line = json.dumps(frame, ensure_ascii=False, allow_nan=False) + "\n"
        if len(line.encode()) > _MAX_FRAME:
            raise ValueError("Prepared workload exceeds the Target frame limit")
        sys.stdout.write(line)


def verify_responses(request_path: Path, response_path: Path) -> None:
    """Require one completed response per actual request in order.

    Raises:
        ValueError: The process omitted, mismatched, or failed a request.
        OSError: A transport capture cannot be read.
    """
    with (
        request_path.open("rb") as outgoing,
        response_path.open("rb") as incoming,
    ):
        for request in outgoing:
            line = incoming.readline(_MAX_FRAME + 1)
            if len(line) > _MAX_FRAME or not line.endswith(b"\n"):
                raise ValueError("Target omitted a complete bounded response")
            response = json.loads(line, object_pairs_hook=_unique)
            if (
                not isinstance(response, dict)
                or response.keys() != {"request_id", "status", "result"}
                or response["request_id"] != json.loads(request)["request_id"]
                or response["status"] != "completed"
                or not isinstance(response["result"], dict)
            ):
                raise ValueError("Target response does not match the request")
        if incoming.read(1):
            raise ValueError("Target sent an unexpected extra response")


def last_frame(path: Path) -> dict[str, object]:
    """Read the last complete object within the application's frame limits."""
    final = None
    with path.open("rb") as source:
        for _ in range(_MAX_REQUESTS):
            line = source.readline(_MAX_FRAME + 1)
            if not line:
                break
            if len(line) > _MAX_FRAME or not line.endswith(b"\n"):
                raise ValueError(
                    "Expected a complete bounded application frame"
                )
            final = record(json.loads(line, object_pairs_hook=_unique))
        if final is None or source.read(1):
            raise ValueError("Expected a finite application exchange")
    return final


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Require unambiguous response identity and status fields."""
    values = dict(pairs)
    if len(pairs) != len(values):
        raise ValueError("Target response contains duplicate fields")
    return values


def main() -> None:
    """Encode prepared input or check responses for the reference launcher."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("input", type=Path)
    prepare.add_argument("--recall", type=json.loads)
    verify = commands.add_parser("verify")
    verify.add_argument("requests", type=Path)
    verify.add_argument("responses", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            write_requests(
                args.input,
                record(args.recall) if args.recall is not None else None,
            )
        else:
            verify_responses(args.requests, args.responses)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Benchmark Agent transport error: {error}\n")


if __name__ == "__main__":
    main()

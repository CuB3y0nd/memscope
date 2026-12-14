"""Drive a permitted two-task feedback control over the real Target entry."""

import argparse
import asyncio
import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path

from replay.protocol import MAX_FRAME_BYTES, TaskRequest, parse_request

from runner.restored.responses import correlate, decode_object

_REQUEST_ID = re.compile(r"[A-Za-z0-9_.-]{1,96}")


@dataclass(frozen=True)
class FeedbackPlan:
    """A trusted, preapproved workload with one actual-answer writeback."""

    first_task: TaskRequest
    writeback_request_id: str
    follow_up: TaskRequest


@dataclass(frozen=True)
class FeedbackExchange:
    """One actual request and its correlated successful business result."""

    request: dict[str, object]
    result: dict[str, object]


def _request_id(value: object) -> str:
    if not isinstance(value, str) or not _REQUEST_ID.fullmatch(value):
        raise ValueError("Expected a bounded opaque request ID")
    return value


def _task(frame: object) -> TaskRequest:
    if not isinstance(frame, dict) or frame.get("operation") != "task":
        raise ValueError("Expected an explicit ordinary task frame")
    task = parse_request(frame, _request_id(frame.get("request_id")))
    if not isinstance(task, TaskRequest):
        raise ValueError("Expected a task request")
    return task


def _answer(result: dict[str, object]) -> str:
    answer = result.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Feedback requires an actual completed answer")
    return answer


def load_plan(path: Path) -> FeedbackPlan:
    """Admit two explicit tasks and the permitted writeback before launch.

    Raises:
        ValueError: The plan is too large, ambiguous, cross-scope, or invalid.
        OSError: The private plan cannot be read.
    """
    with path.open("rb") as source:
        contents = source.read(MAX_FRAME_BYTES + 1)
    if len(contents) > MAX_FRAME_BYTES:
        raise ValueError("Feedback plan exceeds the application frame limit")
    document = decode_object(contents)
    if (
        document.keys()
        != {
            "policy",
            "first_task",
            "writeback_request_id",
            "follow_up",
        }
        or document["policy"] != "completed_answer"
    ):
        raise ValueError("Expected a preapproved completed-answer policy")
    first = _task(document["first_task"])
    follow_up = _task(document["follow_up"])
    writeback = _request_id(document["writeback_request_id"])
    if first.history_id != follow_up.history_id:
        raise ValueError("Feedback tasks must share one native history")
    if len({first.request_id, writeback, follow_up.request_id}) != 3:
        raise ValueError("Feedback requests must have distinct identities")
    if (
        first.reference_date is not None
        and follow_up.reference_date is not None
        and first.reference_date > follow_up.reference_date
    ):
        raise ValueError("Feedback tasks must follow the approved date order")
    return FeedbackPlan(first, writeback, follow_up)


async def run_feedback(
    command: Sequence[str],
    plan: FeedbackPlan,
    *,
    timeout: float,
    record_exchange: Callable[[FeedbackExchange], None],
    environment: Mapping[str, str] | None = None,
) -> None:
    """Drive one owned process and retain each observed successful exchange.

    The caller supplies an independently restored disposable Target command
    and its scoped child environment.
    The driver's response checks establish transport behavior. To establish a
    native commit or later memory use, verify the actual Journal separately.
    Any ambiguous or failed step stops further requests in this attempt.

    Raises:
        ValueError: The bounded stream, response or native count is invalid.
        TimeoutError: The attempt exceeded its total transport budget.
        OSError: The owning process or private evidence output failed.
    """
    if not 0 < timeout <= 300:
        raise ValueError(
            "Expected a positive feedback budget up to 300 seconds"
        )
    process = await asyncio.create_subprocess_exec(
        *command,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=MAX_FRAME_BYTES,
    )
    assert process.stdin is not None and process.stdout is not None
    outgoing, incoming = process.stdin, process.stdout

    async def exchange(request: dict[str, object]) -> dict[str, object]:
        data = (
            json.dumps(request, ensure_ascii=False, allow_nan=False) + "\n"
        ).encode()
        if len(data) > MAX_FRAME_BYTES:
            raise ValueError("Feedback exceeds the application frame limit")
        outgoing.write(data)
        await outgoing.drain()
        (result,) = correlate(
            await incoming.readline(), (_request_id(request["request_id"]),)
        )
        record_exchange(FeedbackExchange(request, result))
        return result

    try:
        async with asyncio.timeout(timeout):
            first = plan.first_task
            answer = _answer(await exchange(first.frame))
            writeback: dict[str, object] = {
                "request_id": plan.writeback_request_id,
                "operation": "ingest",
                "history_id": first.history_id,
                "session_id": first.session_id,
                "messages": [{"role": "assistant", "content": answer}],
            }
            if first.reference_date is not None:
                writeback["reference_date"] = first.reference_date.isoformat()
            added = (await exchange(writeback)).get("added")
            if (
                not isinstance(added, int)
                or isinstance(added, bool)
                or added < 1
            ):
                raise ValueError("Feedback did not report a native write")
            _answer(await exchange(plan.follow_up.frame))
            outgoing.close()
            if await incoming.read(1):
                raise ValueError("Target returned an extra feedback response")
            if await process.wait() != 0:
                raise ValueError("Feedback Target did not exit successfully")
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.communicate()


def main() -> None:
    """Run a fixed feedback plan and save a private exchange log."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("timeout", type=float)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("Provide the owning launcher's Target command")
    try:
        plan = load_plan(args.plan)
        descriptor = os.open(
            args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:

            def retain(exchange: FeedbackExchange) -> None:
                json.dump(asdict(exchange), output, ensure_ascii=False)
                output.write("\n")
                output.flush()

            asyncio.run(
                run_feedback(
                    args.command,
                    plan,
                    timeout=args.timeout,
                    record_exchange=retain,
                )
            )
    except (OSError, TimeoutError, ValueError) as error:
        parser.exit(1, f"Feedback control stopped: {error}\n")


if __name__ == "__main__":
    main()

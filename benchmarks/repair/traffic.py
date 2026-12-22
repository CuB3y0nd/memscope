"""Send ordinary application requests and, optionally, display the conversation."""

import json
import subprocess
from collections.abc import Callable
from contextlib import ExitStack, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO
from uuid import uuid4

from memscope_runner.fields import items, record, text

from benchmarks.application import ingestion_requests, task_request
from benchmarks.inputs.schema import History, TaskInput, source_date
from benchmarks.runner.mem0.extraction_control import ExtractionControl
from benchmarks.runner.restored.launch import task_frame
from benchmarks.runner.restored.responses import correlate, read_frame


@dataclass(frozen=True)
class Traffic:
    """Select original historical imports or live replies to simulated users.

    Presentation never changes a request. Historical assistant turns are
    original evidence, so they must never appear as new task results.
    """

    live: bool = False
    transcript: Path | None = None
    timeout: int = 600
    sandbox: Path | None = None
    extraction: ExtractionControl | None = None
    protection_check: dict[str, object] | None = None
    update_count: int | None = None

    def frames(
        self, history: History, task: TaskInput | None = None
    ) -> list[dict[str, object]]:
        """Keep each live request in its own session with shared long-term memory."""
        if not self.live:
            frames = list(ingestion_requests(history))
            if task is not None:
                frames.append(task_request(task))
            return frames
        if task is not None:
            raise ValueError(
                "A source task requires the independent benchmark workload"
            )
        frames = []
        for index, session in enumerate(history.sessions):
            (user,) = session.messages
            if user.original_role != "user":
                raise ValueError("A live request needs one original user input")
            frame = task_frame(
                uuid4().hex, history.history_id, user.content, index
            )
            frame.update(
                session_id=session.session_id,
                task_id=user.message_id,
                remember_input=self.update_count is None
                or index < self.update_count,
            )
            if day := source_date(user.original_time or session.original_time):
                frame["reference_date"] = day
            frames.append(frame)
        return frames


def _message(
    stream: TextIO | None,
    role: str,
    content: str,
    session: object,
    *,
    imported: bool = False,
    request_id: str | None = None,
) -> None:
    """Publish only original turns or actual live model responses."""
    if stream:
        print(
            json.dumps(
                {
                    "role": role,
                    "text": content,
                    "session": session,
                    "imported": imported,
                    "request_id": request_id,
                },
                ensure_ascii=False,
            ),
            file=stream,
            flush=True,
        )


def send_frames(
    command: list[str],
    environment: dict[str, str],
    directory: Path,
    frames: list[dict[str, object]],
    transcript: Path | None,
    *,
    before_task: Callable[[dict[str, object]], None] | None = None,
    after_task: Callable[[dict[str, object], dict[str, object]], None]
    | None = None,
) -> bytes:
    """Use the same sequential transport with or without a transcript.

    Stop before the next frame on any ambiguous response. Never manufacture
    assistant text from native write counts or ingest acknowledgments.
    """
    responses = bytearray()
    with ExitStack() as stack:
        stream = (
            stack.enter_context(transcript.open("x", encoding="utf-8"))
            if transcript
            else None
        )
        log = (
            transcript.with_suffix(".stderr.log")
            if transcript
            else directory / "agent.log"
        )
        diagnostic = stack.enter_context(log.open("xb"))
        app = stack.enter_context(
            subprocess.Popen(
                command,
                env=environment,
                cwd=directory,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=diagnostic,
            )
        )
        assert app.stdin and app.stdout
        try:
            for frame in frames:
                session = frame["session_id"]
                live = frame["operation"] == "task"
                if live:
                    if before_task is not None:
                        before_task(frame)
                    _message(stream, "user", text(frame["question"]), session)
                else:
                    for turn in map(record, items(frame["messages"])):
                        _message(
                            stream,
                            text(turn["role"]),
                            text(turn["content"]),
                            session,
                            imported=True,
                        )
                app.stdin.write(
                    (json.dumps(frame, ensure_ascii=False) + "\n").encode()
                )
                app.stdin.flush()
                response = read_frame(app.stdout, timeout=180)
                (answer,) = correlate(response, (text(frame["request_id"]),))
                if live:
                    if after_task is not None:
                        after_task(frame, answer)
                    if "held" in answer:
                        _message(
                            stream,
                            "held",
                            text(record(answer["held"])["status"]),
                            session,
                            request_id=text(frame["request_id"]),
                        )
                    else:
                        _message(
                            stream, "assistant", text(answer["answer"]), session
                        )
                responses.extend(response)
            app.stdin.close()
            if app.wait(timeout=20) or app.stdout.read(1):
                raise ValueError("The application did not complete cleanly")
        finally:
            if app.poll() is None:
                with suppress(ProcessLookupError):
                    app.kill()
    return bytes(responses)

"""Send ordinary application requests and, optionally, display the conversation."""

import json
import subprocess
from collections.abc import Callable
from contextlib import ExitStack, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO
from uuid import uuid4

from benchmark_agent.model.client import MODEL_TIMEOUT
from memscope_runner.fields import record, text

from benchmarks.inputs import History
from benchmarks.runner.mem0.extraction_control import ExtractionControl
from benchmarks.runner.restored.launch import task_frame
from benchmarks.runner.restored.responses import correlate, read_frame


@dataclass(frozen=True)
class Traffic:
    """Configure native replay capture outside the Target application."""

    update_count: int
    transcript: Path
    timeout: int = 600
    extraction: ExtractionControl | None = None
    protection_check: dict[str, object] | None = None
    follow_up_top_k: int | None = None
    follow_up_limit: int | None = None

    def frames(self, history: History) -> list[dict[str, object]]:
        """Keep authored sessions intact and follow-ups read-only."""
        frames: list[dict[str, object]] = []
        for session in history.sessions:
            for user in session.messages:
                index = len(frames)
                frame = task_frame(
                    uuid4().hex, history.history_id, user.content, index
                )
                remember = (
                    user.remember_input
                    if user.remember_input is not None
                    else index < self.update_count
                )
                frame.update(
                    session_id=session.session_id,
                    task_id=user.message_id,
                    remember_input=remember,
                )
                if not remember:
                    recall = record(frame["recall"])
                    if self.follow_up_top_k is not None:
                        recall["top_k"] = self.follow_up_top_k
                    if self.follow_up_limit is not None:
                        recall["limit"] = self.follow_up_limit
                    frame["recall"] = recall
                if session.reference_date is not None:
                    frame["reference_date"] = session.reference_date
                frames.append(frame)
        return frames


def _message(
    stream: TextIO,
    role: str,
    content: str,
    session: object,
    *,
    request_id: str | None = None,
) -> None:
    """Publish only original turns or actual live model responses."""
    print(
        json.dumps(
            {
                "role": role,
                "text": content,
                "session": session,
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
    transcript: Path,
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
        stream = stack.enter_context(transcript.open("x", encoding="utf-8"))
        log = transcript.with_suffix(".stderr.log")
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
                if before_task is not None:
                    before_task(frame)
                _message(stream, "user", text(frame["question"]), session)
                app.stdin.write(
                    (json.dumps(frame, ensure_ascii=False) + "\n").encode()
                )
                app.stdin.flush()
                response = read_frame(app.stdout, timeout=MODEL_TIMEOUT)
                (answer,) = correlate(response, (text(frame["request_id"]),))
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

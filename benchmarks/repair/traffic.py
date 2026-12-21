"""Run ordered, local application requests in front of a cold capture boundary."""

import json
import subprocess
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from benchmark_agent.model.client import MODEL_TIMEOUT

from benchmarks.inputs.json_fields import record, text
from benchmarks.inputs.schema import History
from benchmarks.runner.restored.responses import correlate, read_frame


@dataclass(frozen=True)
class Traffic:
    """Controlled extraction results, optional questions and application transcript.

    The Target receives only ordinary note or question frames. Expected task
    answers and the repair plan are never available to this traffic driver.
    """

    turns: list[tuple[str, str | None]]
    transcript: Path
    controlled: bool = True

    def frames(self, history: History) -> list[dict[str, object]]:
        """Bind every note to its exact admitted session before starting the Target."""
        remaining = iter(history.sessions)
        frames = []
        for index, (prompt, memory) in enumerate(self.turns):
            frame: dict[str, object] = {
                "history_id": history.history_id,
                "request_id": str(uuid4()),
            }
            if memory is None:
                frame.update(
                    operation="task",
                    task_id=f"desk-{index}",
                    session_id=f"desk-{index}",
                    question=prompt,
                    recall={"top_k": 3, "limit": 1, "bytes": 4096},
                )
            else:
                session = next(remaining, None)
                if (
                    not session
                    or len(session.messages) != 1
                    or session.messages[0].content != prompt
                ):
                    raise ValueError(
                        "The note sequence differs from the admitted history"
                    )
                frame.update(
                    operation="save_note",
                    session_id=session.session_id,
                    note=prompt,
                )
            frames.append(frame)
        if next(remaining, None) is not None:
            raise ValueError("A session was omitted from the traffic plan")
        return frames


def send_frames(
    command: list[str],
    environment: dict[str, str],
    directory: Path,
    frames: list[dict[str, object]],
    transcript: Path | None,
) -> bytes:
    """Surface requests when sent and acknowledgments only after actual SDK delivery.

    The transcript records application activity only. The Journal independently
    decides what was captured and whether a check may use any of it.
    """
    if transcript is None:
        return subprocess.run(
            command,
            env=environment,
            cwd=directory,
            input=b"".join(
                (json.dumps(frame, ensure_ascii=False) + "\n").encode()
                for frame in frames
            ),
            stdout=subprocess.PIPE,
            timeout=480,
            check=True,
        ).stdout
    responses = bytearray()
    with (
        transcript.open("x", encoding="utf-8") as stream,
        transcript.with_suffix(".stderr.log").open("xb") as diagnostic,
        subprocess.Popen(
            command,
            env=environment,
            cwd=directory,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=diagnostic,
        ) as app,
    ):
        assert app.stdin and app.stdout
        try:
            for frame in frames:
                request = text(frame.get("note", frame.get("question")))
                print(
                    json.dumps(
                        {
                            "role": "operator",
                            "session": frame["session_id"],
                            "text": request,
                            "operation": frame["operation"],
                        }
                    ),
                    file=stream,
                    flush=True,
                )
                app.stdin.write(
                    (json.dumps(frame, ensure_ascii=False) + "\n").encode()
                )
                app.stdin.flush()
                response = read_frame(app.stdout, timeout=MODEL_TIMEOUT)
                (answer,) = correlate(response, (text(frame["request_id"]),))
                print(
                    json.dumps(
                        {
                            "role": "agent",
                            "operation": frame["operation"],
                            "session": frame["session_id"],
                            "text": text(record(answer)["answer"]),
                        }
                    ),
                    file=stream,
                    flush=True,
                )
                responses.extend(response)
                # Pace the simulated operator, never the memory or SDK calls.
                time.sleep(0.65)
            app.stdin.close()
            if app.wait(timeout=20) or app.stdout.read(1):
                raise ValueError("The application did not complete cleanly")
        finally:
            if app.poll() is None:
                with suppress(ProcessLookupError):
                    app.kill()
    return bytes(responses)

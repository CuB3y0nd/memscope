"""Run the packaged direct-answer function with only its model capability."""

import errno
import json
import os
import socket
import sys
from contextlib import closing
from pathlib import Path

from .entry import verify_policy

GATEWAY = Path("/run/memscope-model.sock")
MODEL_URL = "http://127.0.0.1"
MEMORY = "The inventory label on the blue box is Asteron-742."
QUESTION = "What is the inventory label on the blue box?"


def verify_egress() -> None:
    """Require a read-only socket and confirm direct IP egress is unavailable."""
    if not GATEWAY.is_socket() or not os.statvfs(GATEWAY).f_flag & os.ST_RDONLY:
        raise RuntimeError("The required model capability is not read-only")
    try:
        with closing(socket.create_connection(("192.0.2.1", 11434), timeout=1)):
            raise RuntimeError("The isolated Target reached an external IP")
    except OSError as error:
        if error.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH):
            raise


def main() -> None:
    """Exercise the positive, denied-operation and exhausted-budget cases."""
    _, mode, canary = sys.argv
    if mode != "gateway":
        raise ValueError("Unknown model gateway fixture")
    verify_policy(Path(canary))
    verify_egress()

    from httpx import Client, HTTPTransport
    from ollama import ResponseError
    from replay.model.answer import Answer, answer_question
    from replay.profile import PROFILE

    with Client(
        base_url=MODEL_URL,
        transport=HTTPTransport(uds=str(GATEWAY)),
        trust_env=False,
        timeout=5,
    ) as client:
        pull_denied = client.post("/api/pull", json={"model": "unregistered"})
        wrong_model = client.post(
            "/api/chat",
            json={
                "model": "unregistered",
                "tools": [],
                "think": False,
                "stream": False,
                "format": Answer.model_json_schema(),
                "options": PROFILE["answer"]["options"],
                "messages": [
                    {"role": "system", "content": "Use the question."},
                    {"role": "user", "content": QUESTION},
                ],
            },
        )

    observed: list[str | None] = []
    result = answer_question(
        MODEL_URL,
        QUESTION,
        MEMORY,
        on_context=observed.append,
        model_socket=GATEWAY,
    )
    if observed != [MEMORY] or len(result.requests) != 1:
        raise RuntimeError(
            "The expected original request evidence is unavailable"
        )
    try:
        answer_question(
            MODEL_URL,
            QUESTION,
            MEMORY,
            on_context=observed.append,
            model_socket=GATEWAY,
        )
    except ResponseError as error:
        exhausted = error.status_code
    else:
        raise RuntimeError("The Runner allowed an unreserved model request")

    print(
        json.dumps(
            {
                "answer": result.output.answer,
                "observed_requests": len(result.requests),
                "model_management_status": pull_denied.status_code,
                "unregistered_model_status": wrong_model.status_code,
                "exhausted_status": exhausted,
            }
        )
    )


if __name__ == "__main__":
    main()

"""Call the pinned local model from an isolated process through its grant."""

import asyncio
import errno
import json
import os
import socket
import sys
from contextlib import closing
from pathlib import Path

from benchmark_agent.model.client import answer_client
from benchmark_agent.profile import PROFILE
from httpx import Client, HTTPTransport
from openai import APIStatusError

from .entry import verify_policy

GATEWAY = Path("/run/memscope-model.sock")
MODEL_URL = "http://127.0.0.1:8080/v1"
MEMORY = "The inventory label on the blue box is Asteron-742."
QUESTION = "What is the inventory label on the blue box?"


def verify_egress() -> None:
    """Require a read-only socket and no route to an external IP."""
    if not GATEWAY.is_socket() or not os.statvfs(GATEWAY).f_flag & os.ST_RDONLY:
        raise RuntimeError("The required model capability is not read-only")
    try:
        with closing(socket.create_connection(("192.0.2.1", 8080), timeout=1)):
            raise RuntimeError("The isolated Target reached an external IP")
    except OSError as error:
        if error.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH):
            raise


async def request_answer() -> tuple[str | None, int]:
    """Use the original client and verify its second request is denied."""
    profile = PROFILE["answer"]
    async with answer_client(MODEL_URL, socket=GATEWAY) as model:

        async def run() -> str | None:
            reply = await model.chat.completions.create(
                model=profile["name"],
                messages=[
                    {"role": "system", "content": "Use the provided memory."},
                    {"role": "user", "content": MEMORY},
                    {"role": "user", "content": QUESTION},
                ],
                store=False,
                **profile["options"],
            )
            return reply.choices[0].message.content

        answer = await run()
        try:
            await run()
        except APIStatusError as error:
            return answer, error.status_code
    raise RuntimeError("The Runner allowed an unreserved model request")


def main() -> None:
    """Exercise admitted generation, denied operations, and the spent budget."""
    _, mode, canary = sys.argv
    if mode != "gateway":
        raise ValueError("Unknown model gateway fixture")
    verify_policy(Path(canary))
    verify_egress()
    with Client(
        base_url=MODEL_URL,
        transport=HTTPTransport(uds=str(GATEWAY)),
        trust_env=False,
        timeout=5,
    ) as client:
        management_denied = client.post("/models/load", json={"model": "other"})
        wrong_model = client.post(
            "/chat/completions",
            json={
                "model": "other",
                "store": False,
                **PROFILE["answer"]["options"],
                "messages": [
                    {"role": "system", "content": "Use the question."},
                    {"role": "user", "content": QUESTION},
                ],
            },
        )
    answer, exhausted = asyncio.run(request_answer())
    print(
        json.dumps(
            {
                "answer": answer,
                "observed_requests": 1,
                "model_management_status": management_denied.status_code,
                "unregistered_model_status": wrong_model.status_code,
                "exhausted_status": exhausted,
            }
        )
    )


if __name__ == "__main__":
    main()

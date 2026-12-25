"""Trusted connection to the same isolated Codex App Server used for investigation."""

import os

from memscope_runner.fields import record
from memscope_runner.worker import WORKER, dispatch


def account_environment() -> dict[str, str]:
    """The launcher needs the account directory, immutable image and local proxy."""
    return {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "CODEX_HOME",
            "XDG_RUNTIME_DIR",
            "DOCKER_HOST",
            "HTTPS_PROXY",
            "https_proxy",
            "MEMSCOPE_ANALYST_IMAGE",
        )
        if key in os.environ
    }


def request_json(
    prompt: str,
    instructions_text: str,
    output_schema: object,
    *,
    model: str,
    reasoning: str,
    timeout: int,
) -> tuple[dict[str, object], dict[str, object]]:
    """Run an explicitly selected detached evaluation with no Journal or tools."""
    reply = dispatch(
        WORKER,
        "codex",
        {
            "kind": "evaluation",
            "profile": {"model": model, "reasoning": reasoning},
            "seconds": timeout,
            "review": {
                "input": prompt,
                "instructions": instructions_text,
                "schema": output_schema,
            },
        },
        connections=account_environment(),
        timeout=timeout + 150,
    )
    if reply["status"] != "completed" or reply["tools"]:
        raise ValueError("The isolated review did not complete without tools")
    return record(reply["answer"]), {
        **record(reply["usage"]),
        "requested_model": model,
        "reasoning": reasoning,
    }

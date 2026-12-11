"""Verify the model capability against the pinned local Ollama provider."""

import json
import os
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from runner.gateway import answer_gateway
from runner.worker import run_fixture

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).resolve().with_name("fixture")
ANSWER_SCHEMA: dict[str, object] = {
    "additionalProperties": False,
    "description": "Structured answer returned by the replay Target.",
    "properties": {"answer": {"title": "Answer", "type": "string"}},
    "required": ["answer"],
    "title": "Answer",
    "type": "object",
}


def _build(scratch: Path) -> str:
    """Build from the locked Reference Target and return a local image ID."""
    context = scratch / "reference"
    for directory in (
        "benchmarks/inputs",
        "examples/reference-agent/replay",
        "python/sdk",
    ):
        shutil.copytree(
            ROOT / directory,
            context / directory,
            ignore=shutil.ignore_patterns(
                "__pycache__", ".pytest_cache", ".venv"
            ),
        )
    for file in (
        "benchmarks/__init__.py",
        "examples/reference-agent/pyproject.toml",
        "examples/reference-agent/uv.lock",
        "examples/reference-agent/model-profile.json",
        "examples/reference-agent/run.py",
    ):
        destination = context / file
        shutil.copyfile(ROOT / file, destination)
        # Public build inputs must remain readable by the container's non-root user.
        destination.chmod(0o644)
    identity = scratch / "image-id"
    subprocess.run(
        [
            "docker",
            "build",
            "--force-rm",
            "--iidfile",
            str(identity),
            "-f",
            str(ROOT / "deploy/containers/reference-agent.Dockerfile"),
            str(context),
        ],
        check=True,
        timeout=300,
    )
    reference = identity.read_text(encoding="utf-8").strip()
    identity.unlink()
    subprocess.run(
        [
            "docker",
            "build",
            "--force-rm",
            "--network",
            "none",
            "--iidfile",
            str(identity),
            "--build-arg",
            f"REFERENCE_IMAGE={reference}",
            "-f",
            str(FIXTURE / "gateway.Dockerfile"),
            str(FIXTURE),
        ],
        check=True,
        timeout=180,
    )
    return identity.read_text(encoding="utf-8").strip()


def verify_model_gateway(port: int) -> None:
    """Run the one-call preflight and report observed provider usage and cleanup."""
    if not 1 <= port <= 65535:
        raise ValueError("Expected a local Ollama TCP port")
    os.environ["MEMSCOPE_RUNNER_PROBE_CREDENTIAL"] = "host-only control"
    profile = json.loads(
        (ROOT / "examples/reference-agent/model-profile.json").read_bytes()
    )["answer"]
    with TemporaryDirectory(prefix="memscope-runner-model-") as scratch:
        image = _build(Path(scratch))
        with answer_gateway(
            port,
            str(profile["tag"]),
            str(profile["digest"]),
            cast(dict[str, int], profile["options"]),
            ANSWER_SCHEMA,
        ) as (address, usage):
            attempt = run_fixture(image, "gateway", model_socket=address)
        if address.exists():
            raise RuntimeError("The Runner model socket was not removed")
    result = (
        json.loads(attempt.stdout) if attempt.outcome == "completed" else None
    )
    print(
        json.dumps(
            {
                "outcome": attempt.outcome,
                "result": result,
                "usage": [asdict(call) for call in usage],
                "container_cleanup": "verified",
                "socket_cleanup": "verified",
                "model_digest": profile["digest"],
            }
        )
    )
    if attempt.outcome != "completed":
        raise RuntimeError(f"The Runner answer failed: {attempt}")
    if (
        result
        != {
            "answer": "Asteron-742",
            "observed_requests": 1,
            "model_management_status": 403,
            "unregistered_model_status": 403,
            "exhausted_status": 429,
        }
        or len(usage) != 1
        or usage[0].provider_status != 200
        or usage[0].input_tokens is None
        or usage[0].output_tokens is None
    ):
        raise RuntimeError(f"The Runner model check failed: {result}, {usage}")

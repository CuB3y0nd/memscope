"""Verify the model capability against the pinned local Ollama provider."""

import json
import os
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from runner.fixture.entry import (
    DEADLINE_DIGEST,
    DEADLINE_MODEL,
    DEADLINE_OPTIONS,
)
from runner.fixture.provider import PendingResponse, provider
from runner.gateway import answer_gateway
from runner.worker import run_fixture

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).resolve().with_name("fixture")


def build_reference_image(scratch: Path) -> str:
    """Build from the locked Reference Target and return a local image ID."""
    context = scratch / "reference"
    for directory in (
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
        "examples/reference-agent/pyproject.toml",
        "examples/reference-agent/uv.lock",
        "examples/reference-agent/model-profile.json",
        "examples/reference-agent/memory-profile.json",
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
    return reference


def _build(scratch: Path) -> str:
    """Build the direct-answer fixture on the pinned application image."""
    reference = build_reference_image(scratch)
    identity = scratch / "image-id"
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
        ) as capability:
            attempt = run_fixture(
                image,
                "gateway",
                model_socket=capability.address,
                on_deadline=capability.interrupt,
            )
        usage = capability.usage
        if capability.address.exists():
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
    if not isinstance(result, dict) or (
        {
            key: result.get(key)
            for key in (
                "observed_requests",
                "model_management_status",
                "unregistered_model_status",
                "exhausted_status",
            )
        }
        != {
            "observed_requests": 1,
            "model_management_status": 403,
            "unregistered_model_status": 403,
            "exhausted_status": 429,
        }
        or "Asteron-742" not in str(result.get("answer", ""))
        or len(usage) != 1
        or usage[0].provider_status != 200
        or usage[0].input_tokens is None
        or usage[0].output_tokens is None
    ):
        raise RuntimeError(f"The Runner model check failed: {result}, {usage}")


def verify_model_deadline(image: str) -> None:
    """Interrupt one deliberately stalled HTTP reply from an offline client."""
    pending = PendingResponse()
    with (
        provider(DEADLINE_MODEL, DEADLINE_DIGEST, pending=pending) as (
            port,
            posted,
        ),
        answer_gateway(
            port, DEADLINE_MODEL, DEADLINE_DIGEST, DEADLINE_OPTIONS
        ) as capability,
    ):
        attempt = run_fixture(
            image,
            "gateway-deadline",
            model_socket=capability.address,
            on_deadline=capability.interrupt,
        )
    usage = capability.usage
    if (
        attempt.outcome != "timed_out"
        or attempt.exit_code is not None
        or attempt.stdout != b"Runner restrictions verified.\n"
        or not pending.received.is_set()
        or not pending.disconnected.is_set()
        or len(posted) != 1
        or len(usage) != 1
        or usage[0].provider_status is not None
        or usage[0].input_tokens is not None
        or usage[0].output_tokens is not None
        or capability.address.exists()
    ):
        raise RuntimeError(
            "The offline model deadline or cleanup was not verified"
        )
    print(
        "Offline Runner interrupted one in-flight model request, "
        "recorded unknown upstream status and tokens, and verified teardown."
    )

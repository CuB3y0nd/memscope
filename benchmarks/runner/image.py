"""Build the approved Benchmark Agent without submitting models or user files."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def build_agent_image(scratch: Path) -> str:
    """Build from the locked agent and selected model profile, returning its image ID."""
    context = scratch / "agent"
    for directory in (
        "examples/benchmark-agent/benchmark_agent",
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
        "examples/benchmark-agent/pyproject.toml",
        "examples/benchmark-agent/uv.lock",
        "examples/benchmark-agent/model-profile.json",
        "examples/benchmark-agent/memory-profile.json",
        "examples/benchmark-agent/run.py",
    ):
        destination = context / file
        source = ROOT / file
        if file.endswith("/model-profile.json") and (
            configured := os.environ.get("MEMSCOPE_MODEL_PROFILE")
        ):
            source = Path(configured)
        shutil.copyfile(source, destination)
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
            str(ROOT / "deploy/containers/benchmark-agent.Dockerfile"),
            str(context),
        ],
        check=True,
        timeout=300,
    )
    reference = identity.read_text(encoding="utf-8").strip()
    identity.unlink()
    return reference

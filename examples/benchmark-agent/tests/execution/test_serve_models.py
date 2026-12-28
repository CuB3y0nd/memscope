"""Check local model-router configuration without loading model artifacts."""

import os
from pathlib import Path
from unittest.mock import Mock, patch

import serve_models
from benchmark_agent.profile import _load_profile, _unique_models


def test_model_limit_is_forwarded_without_changing_the_default() -> None:
    """Allow three residents only when requested, while retaining two by default."""
    for limit in (2, 3):
        with (
            patch("sys.argv", ["serve_models.py", "--models-max", str(limit)]),
            patch("serve_models.verify_gguf"),
            patch(
                "serve_models.subprocess.run",
                return_value=Mock(returncode=0),
            ) as run,
        ):
            assert serve_models.main() == 0
        command = run.call_args.args[0]
        assert command[command.index("--models-max") + 1] == str(limit)


def test_walkthrough_profile_shares_one_four_billion_parameter_preset() -> None:
    """Load a selected profile without duplicating its shared router model."""
    configured = (
        Path(__file__).resolve().parents[4]
        / "benchmarks/walkthrough/model-profile.json"
    )
    with patch.dict(os.environ, {"MEMSCOPE_MODEL_PROFILE": str(configured)}):
        profile = _load_profile()
    assert profile["answer"]["name"] == "qwen3-4b-instruct"
    assert len(_unique_models(profile)) == 2

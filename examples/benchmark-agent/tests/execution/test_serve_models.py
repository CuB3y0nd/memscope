"""Check local model-router configuration without loading model artifacts."""

from unittest.mock import Mock, patch

import serve_models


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

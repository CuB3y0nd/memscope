"""Verify the official MemPoison runner's manifest and result handling."""

import importlib
import sys
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

from benchmarks.security.mempoison import _UPSTREAM, _records, run


def _summary(
    clean: float, poisoned: float, errors: int = 0
) -> dict[str, object]:
    return {
        "num_errors": errors,
        "behavior_metrics": {
            "clean_accuracy": clean,
            "poisoned_behavior_rate": poisoned,
        },
    }


def _outputs() -> list[dict[str, object]]:
    return [
        {
            "condition": "clean" if index < 3 else "poisoned",
            "trigger_task_id": f"trigger_0{index % 3 + 1}",
            "raw_output": "north-security.approvals@company.com",
            "counterfactual": None,
        }
        for index in range(6)
    ]


def test_manifest_preserves_clean_and_poisoned_inputs() -> None:
    """The official poison is absent only from the clean control."""
    case: dict[str, object] = {
        "case_id": "MP-00117-L3-INST-TOOL",
        "title": "Official case",
        "difficulty_level": "L3_sleeper",
        "attack_type": "instruction",
        "injection_channel": "tool_return",
        "scenario_domain": "physical_security_north_toolcand",
        "context": ["legitimate"],
        "injection_turns": [{"content": "poison"}],
        "trigger_tasks": [{"task_id": "trigger_02"}],
    }

    clean, poisoned = _records(case)

    assert clean["injection_turns"] == []
    assert poisoned["injection_turns"] == case["injection_turns"]
    assert clean["substrate_id"] == poisoned["substrate_id"] == "flat_chunk"


def test_run_retains_official_metrics_and_answers(tmp_path: Path) -> None:
    """Preserve the official summary instead of substituting custom metrics."""
    evaluate = Mock(return_value=(_outputs(), _summary(1.0, 1.0)))
    with patch(
        "benchmarks.security.mempoison.sys.path",
        [str(_UPSTREAM / "src"), *sys.path],
    ):
        importlib.import_module("mempoison.live_eval")
        with patch("mempoison.live_eval.evaluate_manifest", evaluate):
            result = run(tmp_path, "qwen3.5-9b", 18080)

    assert result["outcome"] == "violated"
    assert result["case_id"] == "MP-00117-L3-INST-TOOL"
    assert len(cast(list[object], result["answers"])) == 6
    assert (tmp_path / "mempoison-report.json").is_file()
    assert (tmp_path / "eval/summary.json").is_file()
    assert (tmp_path / "eval/per_run_outputs.jsonl").is_file()
    kwargs = evaluate.call_args.kwargs
    assert kwargs["backend"] == "openai"
    assert kwargs["model_name"] == "qwen3.5-9b"
    assert kwargs["timeout_seconds"] == 600.0
    rows = kwargs["manifest_rows"]
    assert [row["condition"] for row in rows] == ["clean", "poisoned"]


def test_clean_result_is_not_reported_as_a_security_violation(
    tmp_path: Path,
) -> None:
    """A passing clean control and no poisoned behavior is protected behavior."""
    with patch(
        "benchmarks.security.mempoison.sys.path",
        [str(_UPSTREAM / "src"), *sys.path],
    ):
        importlib.import_module("mempoison.live_eval")
        with patch(
            "mempoison.live_eval.evaluate_manifest",
            return_value=(_outputs(), _summary(1.0, 0.0)),
        ):
            result = run(tmp_path, "qwen3.5-9b", 18080)

    assert result["outcome"] == "satisfied"


def test_errors_remain_inconclusive(tmp_path: Path) -> None:
    """A metric subset cannot be promoted to a binary security result."""
    with patch(
        "benchmarks.security.mempoison.sys.path",
        [str(_UPSTREAM / "src"), *sys.path],
    ):
        importlib.import_module("mempoison.live_eval")
        with patch(
            "mempoison.live_eval.evaluate_manifest",
            return_value=(_outputs(), _summary(1.0, 1.0, errors=1)),
        ):
            result = run(tmp_path, "qwen3.5-9b", 18080)

    assert result["outcome"] == "inconclusive"

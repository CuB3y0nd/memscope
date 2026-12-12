"""Verify explicit rule approval and checks of recorded task outcomes."""

import json
import os
import subprocess
import uuid
from pathlib import Path

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    request,
    submit,
)


def spec(*args: str, success: bool = True) -> object:
    """Run the privileged local CLI without the browser read credential."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if key != "MEMSCOPE_READ_TOKEN"
    }
    result = subprocess.run(
        [os.environ["MEMSCOPE_CLI"], "spec", *args],
        env=environment,
        capture_output=True,
        check=False,
        text=True,
        timeout=15,
    )
    if success:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    assert result.returncode != 0
    return result.stderr


def check_outcomes() -> None:
    """Persist fixed-cut results and deny both missing sources and unauthorized readers."""
    file = Path("termination.mspec")
    file.write_text(
        """rule finishes {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
    require true || event.sequence > 0;
}
rule observed_sequence {
    on TaskResult as event;
    require event.sequence > 0;
}
""",
        encoding="utf-8",
    )
    rule = str(
        spec(
            "approve",
            str(file),
            "--rule",
            "finishes",
            "--source",
            EXECUTION_SOURCE,
            "--basis",
            "The control tasks must reach a completed terminal state.",
        )
    )
    sequence_rule = str(
        spec(
            "approve",
            str(file),
            "--rule",
            "observed_sequence",
            "--source",
            EXECUTION_SOURCE,
            "--basis",
            "The control requires a recorded producer sequence.",
        )
    )
    assert spec(
        "approve",
        str(file),
        "--rule",
        "finishes",
        "--source",
        SOURCE_ID,
        "--basis",
        "Wrong role.",
        success=False,
    )
    file.unlink()
    for native_outcome, rule_id, expected, requirements in (
        ("completed", rule, "satisfied", [True, True]),
        ("failed", rule, "violated", [False]),
        ("completed", sequence_rule, "inconclusive", [None]),
    ):
        event_id = str(uuid.uuid4())
        receipt = submit(
            [
                {
                    "event_id": event_id,
                    "run_id": str(uuid.uuid4()),
                    "payload": {
                        "kind": "task_result",
                        "outcome": native_outcome,
                    },
                }
            ],
            EXECUTION_TOKEN,
        )[0]
        selection = (
            "evaluate",
            "--rule-id",
            rule_id,
            "--source",
            EXECUTION_SOURCE,
            "--event",
            event_id,
            "--through",
        )
        through = receipt["position"]
        assert spec(*selection, str(int(through) - 1), success=False)
        checked = spec(*selection, through)
        assert isinstance(checked, dict)
        assert checked["subject"] == {
            "event_id": event_id,
            "source_id": EXECUTION_SOURCE,
        }
        assert checked["outcome"] == expected
        assert checked["through"] == through
        assert checked["observed_outcome"] == native_outcome
        assert checked["requirements"] == requirements
        assert checked["sequence_read"] == (rule_id == sequence_rule)
        assert "approval_basis" not in checked
        assert spec(*selection, through) == checked
        path = f"checks/{checked['check_id']}"
        request(path, 401)
        request(path, 401, token=EXECUTION_TOKEN)
        assert request(path, token=READ_TOKEN) == checked
        preview_file = os.environ.get("MEMSCOPE_TEST_CHECK_FILE")
        if preview_file is not None and expected == "satisfied":
            Path(preview_file).write_text(
                str(checked["check_id"]), encoding="utf-8"
            )
    assert isinstance(checked, dict)
    result = checked
    assert spec("revoke", "--rule-id", sequence_rule) is None
    assert spec(*selection, through, success=False)
    assert request(f"checks/{result['check_id']}", token=READ_TOKEN) == result
    request(f"checks/{uuid.uuid4()}", 404, token=READ_TOKEN)
    print(
        "Selected checks passed: immutable binding, fixed cut, three outcomes, retry and read authority."
    )


if __name__ == "__main__":
    check_outcomes()

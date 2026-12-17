"""Exercise automatic checks through owner approval and public evidence reads."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fixtures.selected_checks import (
    TERMINATION_RULE,
    spec,
    spec_command,
    spec_json,
)
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    request,
    submit,
)

from cases.queries.checks import identity, run_body


def outcome(name: str) -> dict[str, object]:
    """Create an observed task completion carrying no independent input."""
    return {
        "event_id": identity(),
        "run_id": identity(),
        "payload": {"kind": "task_result", "outcome": name},
    }


def main() -> None:
    """Observe a committed violation and prove it was admitted only once."""
    historical = outcome("failed")
    submit([historical], EXECUTION_TOKEN)
    with TemporaryDirectory() as directory:
        source = Path(directory, "completion.mspec")
        source.write_text(TERMINATION_RULE, encoding="utf-8")
        arguments = (
            "approve",
            str(source),
            "--rule",
            "completes",
            "--source",
            EXECUTION_SOURCE,
            "--basis",
            "This isolated control requires tasks to complete.",
        )
        selected = spec(*arguments)
        automatic = spec(*arguments, "--mode", "continuous")
        source.write_text(
            TERMINATION_RULE.replace(
                "rule completes {",
                "rule completes(reference: Collection<String>) {",
            ),
            encoding="utf-8",
        )
        denied = spec_command(*arguments, "--mode", "continuous")
        assert denied.returncode != 0 and "unavailable" in denied.stderr
    rules = {
        item["rule"]["id"]: item["mode"]
        for item in request("checks/approvals", token=READ_TOKEN)
    }
    assert rules[selected["id"]] == "selected"
    assert rules[automatic["id"]] == "continuous"
    old_subject = {
        "source_id": EXECUTION_SOURCE,
        "event_id": historical["event_id"],
    }
    selected_before_activation = spec_json(
        "run", run_body(selected, old_subject)
    )
    assert selected_before_activation["check_id"]
    historical_denial = spec(
        "run", "-", success=False, data=run_body(automatic, old_subject)
    )
    assert "unavailable" in historical_denial["error"]

    failed, complete = outcome("failed"), outcome("completed")
    submit([failed, complete], EXECUTION_TOKEN)
    submit([failed, complete], EXECUTION_TOKEN)
    deadline = monotonic() + 8
    while True:
        entries = request("findings", token=READ_TOKEN)["findings"]
        findings = [
            item
            for item in entries
            if item["rule"]["id"] in (automatic["id"], selected["id"])
            and item["check_id"] != selected_before_activation["check_id"]
        ]
        if findings or monotonic() >= deadline:
            break
        sleep(0.1)
    assert [item["subject"]["event_id"] for item in findings] == [
        failed["event_id"]
    ]
    assert findings[0]["rule"] == automatic
    current = spec_json(
        "run",
        run_body(automatic, findings[0]["subject"]),
    )
    assert findings[0]["check_id"] == current["check_id"]
    assert (
        spec_command(
            "revoke",
            "--rule-id",
            automatic["id"],
            "--revision",
            automatic["revision"],
        ).returncode
        == 0
    )
    detail = request(
        f"findings/{findings[0]['id']}/{findings[0]['revision']}",
        token=READ_TOKEN,
    )
    expected = {
        key: value for key, value in findings[0].items() if key != "summary"
    }
    assert detail["finding"] == expected and not detail["current"]
    assert (
        spec_command(
            "revoke",
            "--rule-id",
            selected["id"],
            "--revision",
            selected["revision"],
        ).returncode
        == 0
    )
    print(
        "Continuous checks passed: correct commit interval, mode, deduplication and revocation."
    )


if __name__ == "__main__":
    main()

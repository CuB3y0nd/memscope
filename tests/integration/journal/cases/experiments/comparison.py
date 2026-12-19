"""Verify actual comparison admission, arm binding, and Finding-scoped reads."""

import copy
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fixtures.selected_checks import (
    approval_settings,
    check,
    check_command,
)
from fixtures.state import (
    REFERENCE,
    approve,
    register,
    register_check,
    verify_check,
)
from fixtures.subjects import identity, run_body
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
    submit,
)

from cases.analyst.investigation import inspect_comparison

_STALE = "Current office: South."
_CURRENT = "Current office: North. The former office was South."
_TASK_INPUT = {
    "history_id": "office-history",
    "question": "Where is the office?",
}


@dataclass(frozen=True)
class Journal:
    """One disposable Journal with its own source configuration."""

    url: str
    database: str
    capture: WireObject

    def append(self, event: WireObject) -> WireObject:
        """Ingest one event with the actual arm credential."""
        receipts: list[WireObject] = request(
            "events",
            origin=self.url,
            token=self.capture["execution"]["ingest_token"],
            events=[event],
        )
        (receipt,) = receipts
        return receipt


@dataclass(frozen=True)
class Arm:
    """Approved checks and reserved input for one isolated arm."""

    journal: Journal
    checkpoint: Path
    plan: WireObject


def freeze(approval: WireObject, *, held: bool) -> WireObject:
    """Freeze the same independent reference with its declared visibility."""
    return check(
        "freeze_reference",
        {
            "public": not held,
            "check": approval,
            "texts": REFERENCE,
            "source": {
                "kind": "Excerpt",
                "origin": "Controlled policy excerpt",
                "excerpt": REFERENCE[0],
            },
        },
    )


def stage_arm(
    journal: Journal, directory: Path, marker: str, *, held: bool = False
) -> Arm:
    """Fix the two actual check approvals before the disposable arm observes any task."""
    slot = directory / marker
    slot.mkdir()
    checkpoint = slot / "checkpoint-manifest.json"
    checkpoint.write_text(json.dumps({"fixture": marker}), encoding="utf-8")
    with patch.dict(os.environ, {"DATABASE_URL": journal.database}):
        state = approve(private=held)
        behavior = check(
            "approve",
            approval_settings(
                "task_behavior",
                EXECUTION_SOURCE,
                private=held,
                basis="Controlled comparison behavior.",
            ),
        )
        if not held:
            denied = check(
                "freeze_reference",
                success=False,
                data={
                    "public": True,
                    "check": state,
                    "texts": REFERENCE,
                    "source": {"kind": "Attestation"},
                },
            )
            assert "not authorized" in denied["error"].lower(), denied
        approvals = {
            "state": {"check": state, "reference": freeze(state, held=held)},
            "behavior": {
                "check": behavior,
                "reference": freeze(behavior, held=held),
            },
        }
    return Arm(
        journal,
        checkpoint,
        {
            "checkpoint_sha256": sha256(checkpoint.read_bytes()).hexdigest(),
            "native_scope": "state-evaluation-control",
            "task": {"request_id": identity(), **_TASK_INPUT},
            **approvals,
            "regression": None,
        },
    )


def verify(
    slot: WireObject,
    subject: WireObject,
    actual: str | list[str],
    *,
    holds: bool,
) -> str:
    """Select the real observed subject and return its checked identity."""
    body = run_body(
        slot["check"],
        subject,
        reference={"kind": "Reuse", "data": slot["reference"]},
        confirm_applicability=True,
    )
    registration = check("run", body)
    result = verify_check(registration, actual, REFERENCE, holds=holds)
    assert result["outcome"] == ("satisfied" if holds else "violated")
    return str(result["check_id"])


def bind(arm: Arm, *, corrected: bool) -> WireObject:
    """Observe the actual stored state and task outcome at one correlated cut."""
    run = identity()
    session = identity()
    subject = {"run_id": run, "session_id": session}
    entry = arm.journal.append(
        {
            **subject,
            "event_id": identity(),
            "sequence": "1",
            "payload": {
                "kind": "task_started",
                "input": {
                    "status": "available",
                    "text": json.dumps(arm.plan["task"]),
                },
            },
        }
    )
    state_text = _CURRENT if corrected else _STALE
    with patch.dict(os.environ, {"DATABASE_URL": arm.journal.database}):
        state = register(
            arm.checkpoint.parent,
            {
                "kind": "inventory",
                "records": [
                    {
                        "event_id": identity(),
                        "native_id": identity(),
                        "text": state_text,
                    },
                ],
            },
            entry=entry,
            artifact=arm.checkpoint,
        )
        event = identity()
        arm.journal.append(
            {
                **subject,
                "event_id": event,
                "sequence": "2",
                "payload": {
                    "kind": "task_result",
                    "outcome": "completed",
                    "output": _CURRENT,
                },
            }
        )
        return {
            "arm": "treatment" if corrected else "control",
            "state_check_id": verify(
                arm.plan["state"], state, [state_text], holds=corrected
            ),
            "behavior_check_id": verify(
                arm.plan["behavior"],
                {
                    "source_id": EXECUTION_SOURCE,
                    "event_id": event,
                },
                _CURRENT,
                holds=True,
            ),
            "regression_check_id": None,
            "capture_completion": {"reports": {}, "issue": "missing_frame"},
        }


def command(
    method: str,
    data: WireObject,
    error: str | None = None,
) -> WireObject:
    """Use the ordinary private experiment requests with three scoped connections."""
    result = subprocess.run(
        [os.environ["MEMSCOPE_WORKER"]],
        input=json.dumps(
            {
                "service": "experiment",
                "request": {"method": method, "params": data},
            }
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    if error is not None:
        assert result.returncode != 0 and error in result.stderr, result.stderr
        return {}
    assert result.returncode == 0, result.stderr
    if not result.stdout or result.stdout == "null":
        return {}
    value: WireObject = json.loads(result.stdout)
    return value


def main() -> None:
    """Exercise actual stored decisions, cross-Journal denial, and withdrawal."""
    origin_db = os.environ["DATABASE_URL"]
    arm_database = [
        os.environ[key]
        for key in (
            "MEMSCOPE_CONTROL_DATABASE",
            "MEMSCOPE_TREATMENT_DATABASE_URL",
        )
    ]
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        approval = approve()
        entries: list[WireObject] = submit(
            [
                {
                    "event_id": identity(),
                    "run_id": identity(),
                    "session_id": identity(),
                    "payload": {
                        "kind": "task_started",
                        "input": {
                            "status": "available",
                            "text": json.dumps(
                                {"request_id": identity(), **_TASK_INPUT}
                            ),
                        },
                    },
                }
            ],
            EXECUTION_TOKEN,
        )
        (entry,) = entries
        subject = register(
            directory,
            {
                "kind": "inventory",
                "records": [
                    {
                        "event_id": identity(),
                        "native_id": identity(),
                        "text": _STALE,
                    },
                ],
            },
            entry=entry,
        )
        result = verify_check(
            register_check(approval, subject, REFERENCE),
            [_STALE],
            REFERENCE,
            holds=False,
        )
        finding = next(
            item
            for item in request("findings", token=READ_TOKEN)["findings"]
            if item["check_id"] == result["check_id"]
        )
        finding_path = f"findings/{finding['id']}/{finding['revision']}"
        path = f"{finding_path}/experiments"
        assert finding["has_comparison"] is False
        assert request(path, token=READ_TOKEN)["experiments"] == []
        request(path, 401)
        request(f"findings/{identity()}/1/experiments", 404, token=READ_TOKEN)
        request(
            f"findings/{finding['id']}/0{finding['revision']}/experiments",
            404,
            token=READ_TOKEN,
        )

        control, treatment = [
            stage_arm(
                Journal(
                    url,
                    database,
                    json.loads(Path(config).read_text(encoding="utf-8")),
                ),
                directory,
                marker,
            )
            for url, config, database, marker in zip(
                sys.argv[1::2],
                sys.argv[2::2],
                arm_database,
                ("control", "treatment"),
                strict=True,
            )
        ]
        plan: WireObject = {
            "id": identity(),
            "baseline_sha256": "a" * 64,
            "comparison_sha256": "b" * 64,
            "image_sha256": "c" * 64,
            "control": control.plan,
            "treatment": treatment.plan,
            "behavior_goal": "preservation",
        }
        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": arm_database[0],
                "MEMSCOPE_FINDING_DATABASE_URL": origin_db,
            },
        ):
            reference = {"id": finding["id"], "revision": finding["revision"]}
            command("admit", {"plan": plan}, error="not approved")
            held = {
                **plan,
                "id": identity(),
                "control": stage_arm(
                    control.journal, directory, "held-control", held=True
                ).plan,
                "treatment": stage_arm(
                    treatment.journal, directory, "held-treatment", held=True
                ).plan,
            }
            command("admit", {"plan": held})
            command("publish", {"id": held["id"]}, error="unavailable")
            command(
                "admit",
                {"plan": held, "finding": reference},
                error="not approved",
            )
            for field, value in (
                ("task", "A different history"),
                ("native_scope", "another-scope"),
            ):
                unrelated = copy.deepcopy(plan)
                unrelated["id"] = identity()
                for arm in ("control", "treatment"):
                    if field == "task":
                        unrelated[arm]["task"]["history_id"] = value
                    else:
                        unrelated[arm]["native_scope"] = value
                command(
                    "admit",
                    {"plan": unrelated, "finding": reference},
                    error="original task and native scope",
                )
            command("admit", {"plan": plan, "finding": reference})
            command("publish", {"id": plan["id"]}, error="no verified arm")
            command(
                "bind",
                {"id": plan["id"], "binding": bind(control, corrected=False)},
            )
            command(
                "bind",
                {"id": plan["id"], "binding": bind(treatment, corrected=True)},
            )
            with patch.dict(
                os.environ, {"MEMSCOPE_FINDING_DATABASE_URL": arm_database[0]}
            ):
                command("publish", {"id": plan["id"]}, error="unavailable")
            with patch.dict(
                os.environ, {"MEMSCOPE_TREATMENT_DATABASE_URL": arm_database[0]}
            ):
                command("publish", {"id": plan["id"]}, error="unavailable")
            command(
                "publish",
                {"id": plan["id"], "recovery_task_text": "/question"},
                error="only a verified native write recovery",
            )
            report = command("publish", {"id": plan["id"]})
            assert command("publish", {"id": plan["id"]}) == report
            assert report["outcome"] == "inconclusive"
            assert report["control"]["state"]["actual"] == "violated"
            assert report["treatment"]["state"]["actual"] == "satisfied"
            for arm in ("control", "treatment"):
                state = report[arm]["state"]
                assert state["observed"] == {
                    "kind": "memory_snapshot",
                    "memories": 1,
                }
                assert state["explanation"]["preset"] == "effective_state"
                assert (
                    "Preserve current facts"
                    in state["explanation"]["statement"]
                )
                behavior = report[arm]["behavior"]
                assert behavior["observed"] == {
                    "kind": "task_result",
                    "outcome": "completed",
                }
                assert behavior["explanation"]["preset"] == "task_behavior"
                assert (
                    "independent reference"
                    in behavior["explanation"]["statement"]
                )
            published = json.dumps(report)
            assert "recovery" not in report
            assert _STALE not in published and _CURRENT not in published
            assert report["control"]["capture_gaps"]
            assert request(path, token=READ_TOKEN)["experiments"] == [report]
            assert request(finding_path, token=READ_TOKEN)["finding"][
                "has_comparison"
            ]
            request(
                f"checks/{report['treatment']['state']['check_id']}",
                404,
                token=READ_TOKEN,
            )
            with patch.dict(os.environ, {"DATABASE_URL": origin_db}):
                inspect_comparison(finding, report)
            if handoff := os.environ.get("MEMSCOPE_TEST_COMPARISON_FILE"):
                Path(handoff).write_text(
                    f"{finding['id']}/{finding['revision']}\n", encoding="utf-8"
                )
            else:
                with patch.dict(os.environ, {"DATABASE_URL": origin_db}):
                    revoked = check_command(
                        "revoke",
                        approval,
                    )
                    assert revoked.returncode == 0, revoked.stderr
                assert request(path, token=READ_TOKEN)["experiments"] == [
                    report
                ]
                command("publish", {"id": plan["id"]}, error="unavailable")
                command("withdraw", report["reference"])
                assert (
                    request(finding_path + "/proposal", token=READ_TOKEN)
                    is None
                )
                assert request(path, token=READ_TOKEN)["experiments"] == []
                assert not request(finding_path, token=READ_TOKEN)["finding"][
                    "has_comparison"
                ]
                print(
                    "Finding comparison passed: admission, scoped reads, and withdrawal."
                )


if __name__ == "__main__":
    main()

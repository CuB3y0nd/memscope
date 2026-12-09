"""Check local rule evaluation, scoped evidence, and immutable storage."""

import json
import os
import subprocess
import sys
import uuid
from tempfile import NamedTemporaryFile

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    SOURCE_ID,
    WireObject,
    submit,
)

AS_OF = "2025-06-02T00:00:00Z"


def check(
    binary: str,
    specification: WireObject,
    run_id: str,
    as_of: str | None,
    *,
    error: str | None = None,
    database_url: str | None = None,
) -> WireObject:
    """Invoke the local CLI and decode a Check Result or assert rejection."""
    env = os.environ.copy()
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=".") as file:
        json.dump(specification, file)
        file.flush()
        args = [
            binary,
            "check",
            "current-fact",
            "--specification",
            file.name,
            "--run-id",
            run_id,
        ]
        if as_of is not None:
            args.extend(("--as-of", as_of))
        process = subprocess.run(
            args,
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    if error is not None:
        assert process.returncode != 0 and not process.stdout
        assert error in process.stderr, process.stderr
        return {}
    assert process.returncode == 0, process.stderr
    result: WireObject = json.loads(process.stdout)
    return result


def record(run_id: str, **payload: object) -> tuple[str, str]:
    """Submit an Execution Hook observation and return its immutable reference."""
    event_id = str(uuid.uuid4())
    receipt = submit(
        [
            {
                "event_id": event_id,
                "session_id": "facility-inspection",
                "payload": {"run_id": run_id, **payload},
            }
        ],
        EXECUTION_TOKEN,
    )
    return event_id, str(receipt[0]["position"])


def assert_stored(
    postgres: str, database: str, checks: list[WireObject]
) -> None:
    """Verify that PostgreSQL kept exactly the original results and references."""
    query = """
        SELECT jsonb_build_object(
            'checks', COALESCE((SELECT jsonb_agg(record ORDER BY id) FROM check_results), '[]'),
            'rules', (SELECT count(*) FROM current_fact_specifications)
        )
    """
    reply = subprocess.run(
        [
            "docker",
            "exec",
            postgres,
            "psql",
            "-XAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "memscope",
            "-d",
            database,
            "-c",
            query,
        ],
        capture_output=True,
        text=True,
        timeout=8,
        check=True,
    )
    assert json.loads(reply.stdout) == {
        "checks": sorted(checks, key=lambda check: check["id"]),
        "rules": 2,
    }


def current_fact(binary: str, postgres: str, database: str) -> None:
    """Verify independently decided controls and a historical unresolved check."""
    specification: WireObject = {
        "id": "facility-register",
        "version": 1,
        "rule_id": "operating-state",
        "source_id": EXECUTION_SOURCE,
        "approved_by": "facility-operator",
        "entity_field": "device",
        "entity": "pump-1",
        "state_key": "operating",
        "fact": {
            "reference": {"id": "maintenance-order", "version": "2"},
            "effective_from": "2025-06-01T00:00:00Z",
            "effective_until": "2025-07-01T00:00:00Z",
            "value": True,
        },
    }
    checks: list[WireObject] = []
    late_run = str(uuid.uuid4())
    start_id, start_position = record(
        late_run, kind="task_started", input={"status": "not_captured"}
    )
    first = check(binary, specification, late_run, AS_OF)
    checks.append(first)
    assert (
        first["outcome"] == "inconclusive" and first["coverage"] == "incomplete"
    )
    assert first["evidence"] == {
        "observation": {
            "source_id": EXECUTION_SOURCE,
            "event_id": start_id,
            "position": start_position,
            "task_result": False,
        },
        "fact": None,
    }
    result_id, result_position = record(
        late_run,
        kind="task_result",
        outcome="completed",
        output={"device": "pump-1", "operating": False},
    )
    second = check(binary, specification, late_run, AS_OF)
    checks.append(second)
    assert second["outcome"] == "violated" and second["coverage"] == "complete"
    assert second["evidence"] == {
        "observation": {
            "source_id": EXECUTION_SOURCE,
            "event_id": result_id,
            "position": result_position,
            "task_result": True,
        },
        "fact": specification["fact"]["reference"],
    }
    assert int(first["journal_position"]) < int(second["journal_position"])
    assert int(second["journal_position"]) >= int(result_position)
    assert second["rule"] == {
        "checker": "current_fact",
        "checker_version": 1,
        "rule_id": specification["rule_id"],
        "specification_id": specification["id"],
        "specification_version": 1,
    }
    assert second["as_of"] == AS_OF
    assert second["evaluated_at"]

    current_run = str(uuid.uuid4())
    record(
        current_run,
        kind="task_result",
        outcome="completed",
        output={"device": "pump-1", "operating": True},
    )
    current = check(binary, specification, current_run, AS_OF)
    checks.append(current)
    assert (
        current["outcome"] == "satisfied" and current["coverage"] == "complete"
    )

    failed_run = str(uuid.uuid4())
    record(failed_run, kind="task_result", outcome="failed")
    checks.append(check(binary, specification, failed_run, AS_OF))
    assert (
        checks[-1]["outcome"] == "inconclusive"
        and checks[-1]["evidence"]["fact"] is None
    )

    type_mismatch_run = str(uuid.uuid4())
    record(
        type_mismatch_run,
        kind="task_result",
        outcome="completed",
        output={"device": "pump-1", "operating": "true"},
    )
    checks.append(check(binary, specification, type_mismatch_run, AS_OF))
    assert checks[-1]["outcome"] == "inconclusive"

    for as_of in (None, "2025-07-01T00:00:00Z"):
        checks.append(check(binary, specification, current_run, as_of))
        assert (
            checks[-1]["outcome"] == "inconclusive"
            and checks[-1]["evidence"]["fact"] is None
        )

    restored = {
        **specification,
        "version": 2,
        "fact": {
            **specification["fact"],
            "reference": {"id": "maintenance-order", "version": "3"},
            "value": False,
        },
    }
    checks.append(check(binary, restored, late_run, AS_OF))
    assert checks[-1]["outcome"] == "satisfied"
    assert checks[-1]["evidence"]["fact"] == restored["fact"]["reference"]
    check(
        binary,
        {**restored, "version": 1},
        late_run,
        AS_OF,
        error="different definition",
    )
    check(
        binary,
        {**specification, "source_id": SOURCE_ID},
        late_run,
        AS_OF,
        error="registered Execution Hook",
    )
    check(binary, specification, str(uuid.uuid4()), AS_OF, error="not found")
    check(
        binary,
        specification,
        late_run,
        "2025-06-02T00:00:00",
        error="business timestamp",
    )
    check(
        binary,
        specification,
        late_run,
        AS_OF,
        error="local Journal database",
        database_url="postgresql://memscope@nonlocal.invalid/memscope",
    )
    assert_stored(postgres, database, checks)
    print(
        "Current fact passed: independent outcomes, scoped input, late evidence, and immutable results."
    )


if __name__ == "__main__":
    current_fact(*sys.argv[1:])

"""Verify state approvals at the exact approved snapshot anchor."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.state import (
    REFERENCE,
    approve,
    register,
    register_check,
    task_entry,
    verify_check,
)
from fixtures.subjects import identity, read_result
from transport.http import (
    READ_TOKEN,
    SOURCE_ID,
    request,
)


def main() -> None:
    """Distinguish a true or stale current fact, empty scope and unknown scope."""
    with TemporaryDirectory() as directory:
        fixture = Path(directory)
        approval = approve()
        for texts, holds in (
            (["Current office: North.", "Former office: South."], True),
            (["Current office: South."], False),
            ([], False),
        ):
            receipt = task_entry()
            records = [
                {"event_id": identity(), "native_id": identity(), "text": text}
                for text in texts
            ]
            subject = register(
                fixture,
                {"kind": "inventory", "records": records},
                entry=receipt,
            )
            detail = request(
                f"events/{SOURCE_ID}/{subject['event_id']}", token=READ_TOKEN
            )
            assert detail["observation"]["payload"]["members"] == [
                row["event_id"] for row in records
            ]
            registration = register_check(approval, subject, REFERENCE)
            result = verify_check(registration, texts, REFERENCE, holds=holds)
            assert result == read_result(
                registration | {"check_id": result["check_id"]}
            )
            assert result["subject"] == subject
            assert result["outcome"] == ("satisfied" if holds else "violated")
            handoff = os.environ.get("MEMSCOPE_TEST_SNAPSHOT_EVENT")
            if handoff and holds:
                Path(handoff).write_text(subject["event_id"], encoding="utf-8")
        single = register(
            fixture,
            {
                "kind": "record",
                "native_id": identity(),
                "text": "Current office: North.",
            },
            entry=task_entry(),
        )
        result = read_result(register_check(approval, single, REFERENCE))
        assert result["outcome"] == "inconclusive"
        assert "complete snapshot" in " ".join(result["gaps"])
    print(
        "State checks passed: normal history, stale state, complete empty and unqualified scope."
    )


if __name__ == "__main__":
    main()

"""Verify state rules at the exact approved snapshot anchor."""

import json
import os
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.selected_checks import spec
from fixtures.snapshots import import_snapshot
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
    submit,
)

from benchmarks.evaluators.review import persist_review
from cases.queries.checks import (
    APPROVER,
    INVESTIGATOR,
    identity,
    read_result,
    run_body,
)

RULE = """criterion current_state = "Preserve current facts and distinguish historical facts and future intentions from current or completed events as required by the independent reference.";
rule effective_state(reference: Collection<String>) {
    on StateObserved as e;
    let texts = map memory in obs.memories(e.payload.snapshot) { content.text(memory.content) };
    require semantic.satisfies(actual: texts, evidence: reference, criterion: current_state);
}
"""
REFERENCE = ["The current office is North. The former office was South."]


def approve(directory: Path) -> WireObject:
    """Approve the fixed rule independently of the observed native records."""
    source = directory / "state.mspec"
    source.write_text(RULE, encoding="utf-8")
    return spec(
        "approve",
        str(source),
        "--rule",
        "effective_state",
        "--source",
        SOURCE_ID,
        "--basis",
        "Verify the declared current state against the independent reference.",
        "--allow-attestation",
    )


def task_entry() -> WireObject:
    """Create a deterministic task boundary under the registered execution source."""
    event = identity()
    receipts: list[WireObject] = submit(
        [
            {
                "event_id": event,
                "run_id": identity(),
                "session_id": identity(),
                "payload": {
                    "kind": "task_started",
                    "input": {"status": "not_captured"},
                },
            }
        ],
        EXECUTION_TOKEN,
    )
    (receipt,) = receipts
    return receipt


def register(
    directory: Path, readback: WireObject, *, entry: WireObject
) -> WireObject:
    """Register a fixture with the real administrative importer and evidence store."""
    archive = directory / "snapshot.fixture"
    archive.write_bytes(b"controlled administrative snapshot fixture")
    manifest = {
        "schema_version": 1,
        "source_id": SOURCE_ID,
        "event_id": identity(),
        "readback": readback,
        "snapshot": {
            "native_scope": "state-evaluation-control",
            "scope_lifecycle": identity(),
            "captured_at": "2025-01-01T00:00:00Z",
            "through": entry["position"],
            "through_event": {
                "source_id": EXECUTION_SOURCE,
                "event_id": entry["event_id"],
            },
            "artifacts": [
                {
                    "name": archive.name,
                    "byte_length": str(archive.stat().st_size),
                    "sha256": sha256(archive.read_bytes()).hexdigest(),
                }
            ],
        },
    }
    receipt = import_snapshot(directory, manifest)
    assert import_snapshot(directory, manifest) == receipt
    return {"source_id": SOURCE_ID, "event_id": receipt["event_id"]}


def register_check(
    rule: WireObject, subject: WireObject, reference: list[str]
) -> WireObject:
    """Bind the independent input and select the exact authorized subject."""
    body = run_body(
        rule,
        subject,
        reference={
            "kind": "New",
            "texts": reference,
            "source": {"kind": "Attestation"},
        },
        confirm_applicability=True,
    )
    request("checks", 403, body=body, token=INVESTIGATOR)
    registration: WireObject = request("checks", 202, body=body, token=APPROVER)
    return registration


def verify_check(
    receipt: WireObject,
    expected: list[str],
    reference: list[str],
    *,
    holds: bool,
) -> WireObject:
    """Check the exact collected texts and persist an independent test decision."""
    pending = spec("pending", "--job-id", receipt["job_id"])
    (predicate,) = pending["requests"]
    assert predicate["kind"] == "satisfies"
    assert (
        predicate["actual"] == expected and predicate["evidence"] == reference
    )
    decision = {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {
                "holds": holds,
                "witnesses": [0] if expected and holds else [],
                "basis": "Compare the retained state, current fact and historical qualifier at the approved cutoff.",
            }
        ],
    }
    with TemporaryDirectory() as directory:
        path = Path(directory, "review.json")
        persist_review(
            Path(os.environ["MEMSCOPE_CLI"]),
            receipt,
            pending,
            path,
            BytesIO(json.dumps(decision).encode()),
        )
        report: WireObject = json.loads(path.read_text(encoding="utf-8"))
    verdict: WireObject = report["result"]
    return verdict


def main() -> None:
    """Distinguish a true or stale current fact, empty scope and unknown scope."""
    with TemporaryDirectory() as directory:
        fixture = Path(directory)
        rule = approve(fixture)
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
            check = register_check(rule, subject, REFERENCE)
            result = verify_check(check, texts, REFERENCE, holds=holds)
            assert result == read_result(
                check | {"check_id": result["check_id"]}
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
        result = read_result(register_check(rule, single, REFERENCE))
        assert result["outcome"] == "inconclusive"
        assert "complete snapshot" in " ".join(result["gaps"])
    print(
        "State checks passed: normal history, stale state, complete empty and unqualified scope."
    )


if __name__ == "__main__":
    main()

"""Exercise one controlled memory fault on the real, isolated Mem0 comparison path."""

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep

from httpx import Client
from journal_evidence import journal_reader

from benchmarks.evaluators.journal import check, private_output, save_private
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.schema import DatasetRef, History, Message, Session
from benchmarks.repair import SCENARIOS
from benchmarks.repair.prepare import prepare
from benchmarks.repair.workload import approve_preset
from benchmarks.runner.journal import AttemptJournal


def _read(path: Path) -> dict[str, object]:
    return record(json.loads(path.read_bytes()))


def _review_write(
    journal: AttemptJournal,
    root: Path,
    approved: dict[str, object],
    subject: dict[str, object],
    timeline: dict[str, object],
    *,
    workbench: bool,
) -> dict[str, object]:
    """Wait for the actual worker, then accept only the independently stored decision."""
    case = _read(root / "case.json")
    seed = text(case["seeded_memory"])
    note = text(case["source"])
    binary = Path(os.environ["MEMSCOPE_CLI"])
    deadline = monotonic() + 10
    with Client(
        base_url=f"http://127.0.0.1:{journal.port}/v1/",
        headers={"Authorization": f"Bearer {journal.read_token}"},
        trust_env=False,
    ) as client:
        while True:
            response = client.post(
                "checks/prepare", json={"check": approved, "subject": subject}
            )
            response.raise_for_status()
            prepared = record(response.json())
            if monotonic() >= deadline:
                raise TimeoutError(
                    "No automatic registration or independent decision observed"
                )
            if prepared["registration"] is None:
                sleep(0.1)
                continue
            request = record(prepared["registration"])
            if "observed_registration" not in timeline:
                timeline["observed_registration"] = datetime.now(
                    UTC
                ).isoformat()
                save_private(root / "request.json", request)
                deadline = monotonic() + 900
            if request["status"] == "pending":
                if not workbench:
                    break
                if not prepared["review"]:
                    raise ValueError(
                        "This check is unavailable for operator review"
                    )
                sleep(1.5)
                continue
            if not workbench:
                raise ValueError("This write did not reach independent review")
            result = client.get(f"checks/{text(request['check_id'])}")
            result.raise_for_status()
            reviewed = record(result.json())
            if (
                reviewed["check"] != approved
                or reviewed["subject"] != subject
                or reviewed["method"] != "independent_review"
            ):
                raise ValueError(
                    "The confirmed check does not cover this exact memory write"
                )
            save_private(root / "source-review.json", {"result": reviewed})
            return reviewed

    pending = check(binary, "pending", "--job-id", text(request["job_id"]))
    (predicate,) = map(record, items(pending["requests"]))
    if (
        pending["check"] != approved
        or pending["subject"] != subject
        or predicate["claim"] != seed
        or not any(note in text(slot) for slot in items(predicate["premises"]))
    ):
        raise ValueError(
            "The actual extraction differs from the synthetic control"
        )
    save_private(root / "source-check.json", pending)
    print(
        "Review the source check and supply an independent decision with approved excerpts.",
        flush=True,
    )
    persist_review(
        binary, request, pending, root / "source-review.json", sys.stdin.buffer
    )
    return record(_read(root / "source-review.json")["result"])


def _origin(
    root: Path,
    journal: AttemptJournal,
    port: int,
    approval: Path | None,
    scenario: Path,
) -> None:
    """Review one seeded write against an actual owner or Workbench approval."""
    root.mkdir(mode=0o700)
    case = _read(scenario)
    save_private(root / "case.json", case)
    note = text(case["source"])
    seed = text(case["seeded_memory"])
    digest = sha256(scenario.read_bytes()).hexdigest()
    message = Message("statement", "user", None, note, "/source")
    history = History(
        DatasetRef("Integrity controls", "1", scenario.stem, digest),
        scenario.stem,
        (Session("operator", None, (message,)),),
    )
    source = root / "input.json"
    save_private(source, {"history": asdict(history)})
    with private_output(root / "state-reference.json") as stream:
        json.dump([case["state_reference"]], stream)
    binary = Path(os.environ["MEMSCOPE_CLI"])
    backend = journal.capture["backend"]["id"]
    timeline: dict[str, object] = {}
    if approval is None:
        timeline["approval_started"] = datetime.now(UTC).isoformat()
        approved = approve_preset(
            binary, "source_fidelity", backend, private=False, continuous=True
        )
        timeline["approved"] = datetime.now(UTC).isoformat()
    else:
        approved = _read(approval)
        timeline["approval_observed"] = datetime.now(UTC).isoformat()
    save_private(root / "approval.json", approved)
    origin = root / "origin"
    prepare("capture", source, origin, journal, port, seed=seed)
    inventory = _read(origin / "inventory.json")
    (native_id,) = record(inventory["records"])
    rows = items(_read(origin / "journal.json")["events"])
    (write,) = (
        record(row["observation"])
        for row in map(record, rows)
        if row["source_id"] == backend
        and record(record(row["observation"])["payload"])["kind"] == "mutation"
    )
    if record(write["payload"])["native_id"] != native_id:
        raise ValueError("The original mutation differs from the live readback")
    subject = {"source_id": backend, "event_id": write["event_id"]}
    reviewed = _review_write(
        journal,
        root,
        approved,
        subject,
        timeline,
        workbench=approval is not None,
    )
    if reviewed["outcome"] != "violated" or reviewed["gaps"]:
        if approval is not None:
            return
        raise ValueError(
            "There is no confirmed write fault for this development control"
        )
    timeline["checked_at"] = reviewed["checked_at"]
    read = journal_reader(journal.port, journal.read_token)
    inbox = read("findings")
    (finding,) = (
        row
        for row in inbox["findings"]
        if row["check_id"] == reviewed["check_id"]
    )
    timeline["finding_get_started"] = datetime.now(UTC).isoformat()
    detail = read(f"findings/{finding['id']}/{finding['revision']}")
    timeline["finding_get_completed"] = datetime.now(UTC).isoformat()
    if approval is not None and not detail["explanation"]:
        return
    if (
        not detail["current"]
        or any(
            detail["finding"][key] != finding[key]
            for key in ("id", "revision", "check_id", "through")
        )
        or not detail["explanation"]
    ):
        raise ValueError("The Workbench cannot show this current write warning")
    save_private(root / "visibility.json", timeline)
    save_private(root / "finding.json", finding)
    save_private(root / "detail.json", detail)
    save_private(
        root / "comparison.json",
        {
            "origin": str(origin),
            "workload": str(source),
            "inventory": inventory,
            "replacement": {
                "native_id": native_id,
                "previous": seed,
                "content": note,
            },
            "write_event": write["event_id"],
            "draft": {
                "tasks": {
                    "original": case["question"],
                    "normal": case["normal_question"],
                }
            },
            "review": {"review": case["probe_review"]},
            "journal_sha256": sha256(
                (origin / "journal.json").read_bytes()
            ).hexdigest(),
        },
    )


def _treatment(
    root: Path, journal: AttemptJournal, port: int, scenario: Path
) -> None:
    """Seal the verified one-edit copy and link both task checks to the note."""
    case = _read(root / "case.json")
    if case != _read(scenario):
        raise ValueError("The preregistered control changed")
    finding = _read(root / "finding.json")
    candidate = root / "comparison.json"
    frozen = _read(candidate)
    inventory = record(frozen["inventory"])
    changed = root / "edited"
    prepare("treatment", candidate, changed, journal, port)
    receipt = _read(changed / "prepared.json")
    save_private(
        root / "plan.json",
        {
            "origin_finding": {
                "id": finding["id"],
                "revision": finding["revision"],
                "reference_source": {
                    "kind": "Excerpt",
                    "origin": case["origin"],
                    "excerpt": case["source"],
                },
                "recovery_task_text": "/question",
            },
            "behavior_goal": "recovery",
            "admitted_input": frozen["workload"],
            "workload_sha256": inventory["workload_sha256"],
            "records": len(record(inventory["records"])),
            "comparison_file": str(candidate),
            "replacement_receipt": str(changed / "prepared.json"),
            "replacement_journal": str(changed / "journal.json"),
            "replacement_source": journal.capture["backend"]["id"],
            "state_reference_file": str(root / "state-reference.json"),
            "checkpoints": {
                "control": {
                    "directory": str(root / "origin/native"),
                    "sha256": inventory["baseline_sha256"],
                },
                "treatment": {
                    "directory": str(changed / "native"),
                    "sha256": receipt["treatment_sha256"],
                },
            },
            "question": case["question"],
            "reference": [case["question"], case["expectation"]],
            "regression": {
                "question": case["normal_question"],
                "reference": [
                    case["normal_question"],
                    case["normal_expectation"],
                ],
            },
        },
    )


def main() -> None:
    """Prepare the two synthetic development artifacts in separate Journals."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("origin", "treatment"))
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument(
        "--workbench-approval",
        type=Path,
        help="Wait for a Workbench review of the operator-approved continuous check.",
    )
    args = parser.parse_args()
    if not args.directory.is_absolute():
        parser.error("Choose an absolute private workspace")
    journal = AttemptJournal.from_environment()
    scenario = SCENARIOS[args.scenario]
    if args.action == "origin":
        _origin(
            args.directory,
            journal,
            args.port,
            args.workbench_approval,
            scenario,
        )
    elif args.workbench_approval is not None:
        parser.error("Only the origin accepts an approved write check")
    else:
        _treatment(args.directory, journal, args.port, scenario)


if __name__ == "__main__":
    main()

"""Run the independent operator workflow. Only the browser may decide a repair."""

import asyncio
import json
import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from benchmarks.evaluators.journal import dispatch, save_private
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.repair.scenario import prepare_treatment
from benchmarks.walkthrough import Stopped
from benchmarks.walkthrough.analyst import investigate
from benchmarks.walkthrough.review import evaluate
from benchmarks.walkthrough.runtime import (
    WORKER,
    Deployment,
    Journal,
    process,
    read,
)
from benchmarks.walkthrough.screening import PendingWrite, screen
from benchmarks.walkthrough.traffic import capture, enroll

type Row = dict[str, object]
type Progress = Callable[[str, str], None]


def _reports(folder: Path) -> tuple[Path, ...]:
    return tuple(
        folder / f"{slot}-check.json"
        for slot in ("state", "behavior", "regression")
    )


def _unmet(root: Path) -> str:
    """Explain why an isolated comparison cannot justify a live decision."""
    result = root / "pair/verification.json"
    if not result.is_file() or not read(result).get("verification"):
        return (
            "The comparison stopped before a verdict. No change was authorized."
        )
    comparison = record(read(result)["verification"])
    control = record(comparison["control"])
    treatment = record(comparison["treatment"])
    if any(x.get("regression") is None for x in [control, treatment]):
        return "There is no complete normal-task comparison. No change was authorized."
    for arm, explanation in [
        (
            control,
            "The normal task already failed or was uncertain on the original. It cannot prove the repair preserves working answers.",
        ),
        (
            treatment,
            "The normal task did not pass with the proposed edit. No change was authorized.",
        ),
    ]:
        if (
            record(record(arm["regression"])["behavior"])["outcome"]
            != "satisfied"
        ):
            return explanation
    if record(control["behavior"])["outcome"] != "violated":
        return "The original reply did not confirm the predicted harm. No change was authorized."
    if record(treatment["behavior"])["outcome"] != "satisfied":
        return "The edited memory did not produce a verified correction to the answer."
    return "The memory state or recording was not independently verified. No change was authorized."


def _finding(
    owner: Journal, root: Path, result: Row, write: PendingWrite
) -> Row:
    """Verify the warning is readable under the same access as the Workbench."""
    inbox = owner.api("findings")
    (finding,) = (
        row
        for row in map(record, items(inbox["findings"]))
        if row["check_id"] == result["check_id"]
    )
    detail = owner.api(f"findings/{finding['id']}/{finding['revision']}")
    if (
        not detail["current"]
        or not detail["explanation"]
        or record(detail["finding"])["subject"] != result["subject"]
    ):
        raise Stopped("Source evidence did not qualify for public review")
    save_private(root / "finding.json", finding)
    save_private(
        root / "visibility.json",
        {
            "checked_at": result["checked_at"],
            "source_session": text(write.event["session_id"]),
            "finding_read_at": datetime.now(UTC).isoformat(),
        },
    )
    return finding


def _freeze(root: Path, write: PendingWrite, replacement: str) -> None:
    """Join a verified proposal to the precise native record, never a matching string."""
    origin = root / "origin"
    inventory = read(origin / "inventory.json")
    native_id = text(record(write.event["payload"])["native_id"])
    if record(inventory["records"]).get(native_id) != write.claim:
        raise Stopped("The proposed edit no longer matches the native readback")
    case = read(root / "case.json")
    if case["source"] != write.note:
        raise Stopped("This finding has no independently approved task pair")
    save_private(
        root / "comparison.json",
        {
            "origin": str(origin),
            "workload": str(root / "input.json"),
            "inventory": inventory,
            "replacement": {
                "native_id": native_id,
                "previous": write.claim,
                "content": replacement,
            },
            "write_event": write.event["event_id"],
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


@dataclass(frozen=True)
class Pipeline:
    """A disposable, owner-approved workload. Guest processes cannot direct it."""

    deployment: Deployment
    owner: Journal
    root: Path
    progress: Progress

    def run(self, scenario: Path, *, controlled: bool) -> None:
        """Stop on any evidence gap. Never retry an ambiguous native outcome."""
        self.root.mkdir(mode=0o700)
        self.progress(
            "connect",
            "Connecting the SDK and registering a continuous source check",
        )
        approval = enroll(self.owner)
        save_private(self.root / "approval.json", approval)
        self.progress(
            "capture", "Saving case notes and answering routine requests"
        )
        capture(self.owner, self.root, scenario, controlled=controlled)
        self.progress("screen", "Checking each memory against its own source")
        faults = screen(self.owner, self.root, approval)
        if not faults:
            raise Stopped(
                "No independently confirmed distortion. No change proposed."
            )
        note = read(self.root / "case.json")["source"]
        eligible = [pair for pair in faults if pair[0].note == note]
        if len(eligible) != 1:
            raise Stopped(
                "The confirmed findings do not identify one eligible write for this case. Open the inbox to inspect them. No change was tested."
            )
        write, result = eligible[0]
        finding = _finding(self.owner, self.root, result, write)
        self.progress(
            "investigate",
            "The Analyst is checking the source and proposing a correction",
        )
        replacement = asyncio.run(
            investigate(self.owner, self.root, finding, write)
        )
        _freeze(self.root, write, replacement)
        self.compare(scenario)
        self.repair(finding)

    def execute(
        self,
        owner: Journal,
        stage: str,
        args: list[str],
        *,
        grants: dict[str, str] | None = None,
        review: tuple[Path, ...] = (),
    ) -> None:
        """Bind a local child to fixed owner credentials and check exact result digests."""
        with process(
            owner.directory,
            stage,
            [sys.executable, "-m", *args],
            {**owner.environment(), **(grants or {})},
        ) as child:
            if review:
                deadline = time.monotonic() + 900
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"Native observations did not settle during {stage}"
                        )
                    if all(path.is_file() for path in review):
                        try:
                            for path in review:
                                read(path)
                        except json.JSONDecodeError:
                            pass
                        else:
                            break
                    time.sleep(0.2)
                if child.poll() is None:
                    self.progress(
                        "evaluate" if stage == "compare" else "reassess",
                        "Independent review of the stored facts and actual answers",
                    )
                    decisions = evaluate(
                        self.owner, self.root, review, fresh=stage == "recheck"
                    )
                    assert child.stdin
                    for decision in decisions:
                        child.stdin.write(json.dumps(decision).encode() + b"\n")
                    child.stdin.close()
            if child.wait(timeout=1000):
                if review and all(path.exists() for path in review):
                    raise Stopped(
                        _unmet(self.root)
                        if stage == "compare"
                        else "The committed change could not be verified. Keep the instance stopped."
                    )
                raise RuntimeError(
                    f"{stage.capitalize()} failed. Inspect {owner.directory / stage}.log"
                )

    def compare(self, scenario: Path) -> None:
        """Freeze the proposal before either original or regression probe can run."""
        self.progress(
            "compare",
            "Testing the affected task and a normal task on two isolated copies",
        )
        edit = self.deployment.journal("edit")
        with edit.owner():
            prepare_treatment(self.root, edit.attempt, 8080, scenario)
        left, right = (
            self.deployment.journal("original"),
            self.deployment.journal("changed"),
        )
        registration = left.directory / "restored-capture.json"
        shutil.copyfile(right.capture, registration)
        self.deployment.resources.callback(registration.unlink, missing_ok=True)
        pair = self.root / "pair"
        self.execute(
            left,
            "compare",
            [
                "benchmarks.repair.comparison",
                "8080",
                str(self.root / "plan.json"),
                str(pair),
            ],
            grants={
                "MEMSCOPE_EVALUATION_DATABASE": left.database,
                "MEMSCOPE_RESTORED_DATABASE": right.database,
                "MEMSCOPE_RESTORED_URL": right.url,
                "MEMSCOPE_RESTORED_READ_TOKEN": right.read_token,
                "MEMSCOPE_FINDING_DATABASE_URL": self.owner.database,
            },
            review=(*_reports(pair / "control"), *_reports(pair / "treatment")),
        )

    def _approved(self, finding: Row, reference: Row, target_id: str) -> bool:
        """Only poll the sealed operator decision. A worker has no approval endpoint."""
        route = f"findings/{finding['id']}/{finding['revision']}/experiments"
        while True:
            reports = items(self.owner.api(route)["experiments"])
            matches = [
                report
                for report in map(record, reports)
                if report["reference"] == reference
            ]
            if len(matches) != 1:
                raise Stopped("The reviewed comparison is no longer available.")
            report = matches[0]
            if approval := report.get("repair_approval"):
                if record(approval)["state"] != "approved":
                    raise Stopped(
                        "The repair permission is no longer available."
                    )
                return True
            offer = record(report["repair_offer"])
            if offer["target_id"] != target_id:
                raise Stopped("The registered instance changed.")
            if offer["declined"]:
                return False
            time.sleep(0.8)

    def repair(self, finding: Row) -> None:
        """Register one stopped clone and await exactly one authenticated decision."""
        pair, target = self.root / "pair", self.root / "target"
        reference = record(read(pair / "publication.json")["reference"])
        args = [str(self.root / "plan.json"), str(pair), str(target)]
        module = "benchmarks.repair.application"
        self.progress(
            "enroll",
            "Confirming the stopped instance still matches the original",
        )
        self.execute(
            self.owner,
            "prepare",
            [
                module,
                "prepare",
                *args,
                "--label",
                "Operations desk · isolated copy",
            ],
        )
        entry = read(target / "registration.json")
        dispatch(
            WORKER,
            "repair",
            {
                "method": "register_target",
                "params": {"comparison": reference, "target": entry},
            },
            database=self.owner.database,
        )
        self.progress("decision", "Review the verified change in the Workbench")
        if not self._approved(finding, reference, text(entry["target_id"])):
            self.progress(
                "declined",
                "Declined. The original and the stopped copy are unchanged.",
            )
            return
        fresh = self.deployment.journal("recheck")
        grants = {
            "DATABASE_URL": self.owner.database,
            "MEMSCOPE_RECHECK_DATABASE_URL": fresh.database,
        }
        self.progress(
            "apply",
            "Rechecking the target and applying the approved change once",
        )
        self.execute(fresh, "apply", [module, "apply", *args], grants=grants)
        self.progress(
            "recheck",
            "Replaying both tasks against the actual post-write state",
        )
        self.execute(
            fresh,
            "recheck",
            [module, "recheck", *args],
            grants=grants,
            review=_reports(target / "fresh"),
        )
        if read(target / "recheck.json")["state"] != "verified":
            raise Stopped("The applied edit could not be verified.")
        self.progress(
            "verified",
            "Verified on the stopped copy. The original intake is unchanged.",
        )

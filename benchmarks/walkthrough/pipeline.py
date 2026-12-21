"""Run the independent operator workflow. Only the browser may decide a repair."""

import asyncio
import json
import shutil
import sys
import time
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Event
from urllib.parse import urlencode

from benchmark_agent.model.client import MODEL_TIMEOUT

from benchmarks.evaluators.journal import dispatch, private_output, save_private
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.repair import SCENARIOS
from benchmarks.repair.scenario import prepare_treatment
from benchmarks.walkthrough import Stopped, failure_cause
from benchmarks.walkthrough.analyst import investigate
from benchmarks.walkthrough.review import evaluate
from benchmarks.walkthrough.runtime import (
    MODEL_PORT,
    WORKER,
    Deployment,
    Journal,
    process,
    read,
)
from benchmarks.walkthrough.screening import (
    PendingWrite,
    Screening,
    observation_rows,
)
from benchmarks.walkthrough.traffic import enroll

type Row = dict[str, object]
type Progress = Callable[[str, str], None]
Publish = Callable[[str, Row], None]
REPLAY_TIMEOUT = 1800
COMPARISON_TIMEOUT = 2 * (2 * MODEL_TIMEOUT) + 300


@dataclass(frozen=True)
class Offer:
    """An exact, published comparison awaiting a decision on its own copy."""

    reference: Row
    target_id: str


def _event_page(owner: Journal) -> Row:
    """Read a fixed Journal boundary, even when it spans several pages."""
    query = {"include_runs": "true", "limit": "100"}
    page = owner.api("events?" + urlencode(query))
    through = page["through"]
    rows = items(page["events"]).copy()
    while page["next_cursor"] is not None:
        query["after"] = text(page["next_cursor"])
        page = owner.api("events?" + urlencode(query))
        if page["through"] != through:
            raise ValueError(
                "The replay was read across different Journal boundaries"
            )
        rows.extend(items(page["events"]))
    return {**page, "events": rows}


def _publish_capture(
    rows: list[Row], through: object, publish: Publish
) -> None:
    """Bind answers and stored memory observations to the exact task."""
    runs = {}
    writes: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in rows:
        event = record(row["observation"])
        if event["session_id"] is None or event["run_id"] is None:
            continue
        session, run = text(event["session_id"]), text(event["run_id"])
        kind = record(event["payload"])["kind"]
        if kind == "task_result":
            runs[session] = {
                "id": run,
                "source": row["source_id"],
                "through": through,
            }
        elif kind == "mutation" and row.get("observed_version_id"):
            writes.setdefault((session, run), []).append(
                {
                    "source": text(row["source_id"]),
                    "id": text(event["event_id"]),
                }
            )
    saved = {
        session: writes.get((session, text(ref["id"])), [])
        for session, ref in runs.items()
    }
    publish("capture", {"runs": runs, "saved": saved, "through": through})


def _reports(folder: Path) -> tuple[Path, ...]:
    return tuple(
        folder / f"{slot}-check.json"
        for slot in ("state", "behavior", "regression")
    )


class ComparisonOutcome(Stopped):
    """A comparison ended without permission to apply a repair."""

    def __init__(self, stage: str, explanation: str) -> None:
        """Retain the typed outcome and its rationale for private diagnostics."""
        super().__init__(explanation)
        self.stage = stage


def _unmet(root: Path) -> ComparisonOutcome:
    """Explain why an isolated comparison cannot justify a live decision."""
    result = root / "pair/verification.json"
    if not result.is_file() or not read(result).get("verification"):
        return ComparisonOutcome(
            "inconclusive", "The comparison ended before a verdict."
        )
    comparison = record(read(result)["verification"])
    control = record(comparison["control"])
    treatment = record(comparison["treatment"])
    if any(x.get("regression") is None for x in [control, treatment]):
        return ComparisonOutcome(
            "inconclusive", "There is no complete normal-task comparison."
        )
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
        outcome = record(record(arm["regression"])["behavior"])["outcome"]
        if outcome != "satisfied":
            return ComparisonOutcome(
                "regression"
                if arm is treatment and outcome == "violated"
                else "inconclusive",
                explanation,
            )
    original = record(control["behavior"])["outcome"]
    if original == "satisfied":
        return ComparisonOutcome(
            "impact_not_reproduced",
            "The original answer already met the tested requirement.",
        )
    if original != "violated":
        return ComparisonOutcome(
            "inconclusive",
            "The original answer was inconclusive for this requirement.",
        )
    edited = record(treatment["behavior"])["outcome"]
    if edited == "violated":
        return ComparisonOutcome(
            "repair_failed", "The edited memory did not correct the answer."
        )
    return ComparisonOutcome(
        "inconclusive", "The memory state or recording could not be verified."
    )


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


def _freeze(
    root: Path, intake: Path, write: PendingWrite, replacement: str
) -> None:
    """Join a verified proposal to the precise native record, never a matching string."""
    origin = intake / "origin"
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
            "workload": str(intake / "input.json"),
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
    namespace: str = ""

    def run(self, scenario: Path, publish: Publish) -> None:
        """Let the replay and checking overlap. Each finding owns its proposal and tests."""
        self.root.mkdir(mode=0o700)
        self.progress(
            "capture",
            "Connecting the SDK and registering a continuous source check",
        )
        approval = enroll(self.owner)
        save_private(self.root / "approval.json", approval)
        self.progress("capture", "Replaying the full shift")
        done = Event()
        with ThreadPoolExecutor(max_workers=1) as executor:
            worker = executor.submit(self._monitor, approval, done, publish)
            try:
                # Local native clients and the subscription keep independent
                # environments, even when capture and review run together.
                with process(
                    self.owner.directory,
                    "capture-shift",
                    [
                        sys.executable,
                        "-m",
                        "benchmarks.walkthrough.traffic",
                        str(self.root),
                        str(scenario),
                    ],
                    self.owner.environment(),
                ) as child:
                    if child.wait(timeout=REPLAY_TIMEOUT):
                        raise Stopped(
                            "The local application could not replay the full shift. See Workbench activity and the capture log."
                        )
                original = read(self.root / "origin/journal.json")
                _publish_capture(
                    observation_rows(original), original["through"], publish
                )
                self.progress("conversation_done", "Full shift replayed")
            finally:
                done.set()
            branches = worker.result()
        offers = []
        for branch, finding, write, replacement in branches:
            try:
                matched = [
                    path
                    for path in SCENARIOS.values()
                    if read(path)["source"] == write.note
                ]
                if len(matched) != 1:
                    branch.progress(
                        "untested",
                        "Proposal ready. This note has no approved task pair for verification.",
                    )
                    continue
                case = read(matched[0])
                save_private(branch.root / "case.json", case)
                with private_output(
                    branch.root / "state-reference.json"
                ) as stream:
                    json.dump([case["state_reference"]], stream)
                _freeze(branch.root, self.root, write, replacement)
                branch.compare(matched[0])
                offer = branch.offer()
                offers.append((branch, finding, offer))
            except Exception as error:
                branch.failed(error, stage="comparison_error")
        # Present every eligible offer before waiting on any decision.
        while offers:
            for branch, finding, offer in offers[:]:
                try:
                    verdict = branch.decision(finding, offer)
                    if verdict is None:
                        continue
                    if verdict:
                        branch.apply()
                    else:
                        branch.progress(
                            "declined",
                            "Declined. The proposed edit was not applied.",
                        )
                except Exception as error:
                    branch.failed(error, stage="repair_error")
                offers.remove((branch, finding, offer))
            if offers:
                time.sleep(0.8)

    def _monitor(
        self, approval: Row, done: Event, publish: Publish
    ) -> list[tuple["Pipeline", Row, PendingWrite, str]]:
        """Review one early batch and drain the rest after capture. Send turns serially."""
        screening = Screening(self.owner, self.root, approval)
        branches: list[tuple[Pipeline, Row, PendingWrite, str]] = []
        waiting: list[tuple[Pipeline, Row, PendingWrite]] = []
        count = 0

        def discovered(write: PendingWrite, result: Row) -> None:
            nonlocal count
            count += 1
            key = str(count)
            branch_root = self.root / f"finding-{key}"
            branch_root.mkdir(mode=0o700)
            finding = _finding(self.owner, branch_root, result, write)
            publish(
                key,
                {
                    "summary": finding["summary"],
                    "reference": f"{finding['id']}/{finding['revision']}",
                    "session": write.event["session_id"],
                    "stage": "queued",
                    "message": "Source discrepancy found. Investigation queued automatically.",
                },
            )

            def progress(stage: str, message: str) -> None:
                publish(key, {"stage": stage, "message": message})

            branch = replace(
                self, root=branch_root, progress=progress, namespace=f"f{key}_"
            )
            waiting.append((branch, finding, write))

        early = False
        while True:
            finished = done.is_set()
            if finished and (self.root / "origin/journal.json").is_file():
                page = read(self.root / "origin/journal.json")
            else:
                page = _event_page(self.owner)
            rows = observation_rows(page)
            _publish_capture(rows, page["through"], publish)
            candidates = screening.candidates(rows)
            eligible = [pair for pair in candidates if pair[1]]
            if finished or (not early and len(eligible) >= 3):
                self.progress(
                    "screen",
                    "Checking stored memories against their recorded sources",
                )
                screening.review(
                    candidates if finished else eligible, discovered
                )
                publish("check", {"complete": finished})
                early = True
                for branch, finding, write in waiting:
                    branch.progress(
                        "investigate",
                        "The source check triggered a scoped Analyst investigation.",
                    )
                    try:
                        replacement = asyncio.run(
                            investigate(self.owner, branch.root, finding, write)
                        )
                        branch.progress(
                            "proposed",
                            "The Analyst proposed a single-memory change.",
                        )
                        branches.append((branch, finding, write, replacement))
                    except Exception as error:
                        branch.failed(error, stage="investigation_error")
                waiting.clear()
            if finished:
                save_private(self.root / "coverage.json", screening.coverage())
                return branches
            done.wait(0.75)

    def failed(self, error: Exception, *, stage: str) -> None:
        """Record nested diagnostics locally and expose only the failed phase."""
        save_private(
            self.root / "failure.json",
            {"detail": "".join(traceback.format_exception(error))},
        )
        cause = failure_cause(error)
        if isinstance(cause, ComparisonOutcome):
            stage = cause.stage
        elif isinstance(cause, Stopped):
            stage = "paused"
        self.progress(
            stage,
            str(cause)
            if isinstance(cause, Stopped)
            else stage.replace("_", " "),
        )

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
            self.namespace + stage,
            [sys.executable, "-m", *args],
            {**owner.environment(), **(grants or {})},
        ) as child:
            if review:
                deadline = time.monotonic() + COMPARISON_TIMEOUT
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
                comparison = self.root / "pair/verification.json"
                if stage == "compare" and comparison.is_file():
                    report = read(comparison)
                    if report.get("failure") is None and report.get(
                        "verification"
                    ):
                        raise _unmet(self.root)
                if (
                    review
                    and all(path.exists() for path in review)
                    and stage == "recheck"
                ):
                    raise ComparisonOutcome(
                        "recheck_inconclusive",
                        "The committed change could not be verified. Keep the instance stopped.",
                    )
                raise RuntimeError(
                    f"{stage.capitalize()} failed. Inspect {owner.directory / (self.namespace + stage)}.log"
                )

    def compare(self, scenario: Path) -> None:
        """Freeze the proposal before either original or regression probe can run."""
        self.progress(
            "compare",
            "Testing the affected task and a normal task on two isolated copies",
        )
        edit = self.deployment.journal(self.namespace + "edit")
        with edit.owner():
            prepare_treatment(self.root, edit.attempt, MODEL_PORT, scenario)
        left, right = (
            self.deployment.journal(self.namespace + "original"),
            self.deployment.journal(self.namespace + "changed"),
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
                str(MODEL_PORT),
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

        if not (pair / "publication.json").exists():
            raise _unmet(self.root)

    def decision(self, finding: Row, offer: Offer) -> bool | None:
        """Read the exact browser decision without holding up another finding."""
        route = f"findings/{finding['id']}/{finding['revision']}/experiments"
        reports = items(self.owner.api(route)["experiments"])
        matches = [
            row
            for row in map(record, reports)
            if row["reference"] == offer.reference
        ]
        if len(matches) != 1:
            raise Stopped("The reviewed comparison is no longer available.")
        report = matches[0]
        if approval := report.get("repair_approval"):
            if record(approval)["state"] != "approved":
                raise Stopped("The repair permission is no longer available.")
            return True
        registered = record(report["repair_offer"])
        if registered["target_id"] != offer.target_id:
            raise Stopped("The registered instance changed.")
        return False if registered["declined"] else None

    def offer(self) -> Offer:
        """Register this finding's verified edit on its own stopped copy."""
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
                f"Agent replay · finding {self.namespace[1:-1]} copy",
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
        return Offer(reference, text(entry["target_id"]))

    def apply(self) -> None:
        """Apply once, then require fresh independent evidence."""
        args = [
            str(self.root / "plan.json"),
            str(self.root / "pair"),
            str(self.root / "target"),
        ]
        target = self.root / "target"
        module = "benchmarks.repair.application"
        fresh = self.deployment.journal(self.namespace + "recheck")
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

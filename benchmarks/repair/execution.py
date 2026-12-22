"""Drive the local Mem0 Runner for reviewed plans, independent of replay."""

import json
import shutil
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from memscope_runner.fields import items, record, text
from memscope_runner.worker import WORKER, dispatch, read, save_private
from memscope_runner.workflow import Row, Stopped, failure_cause
from memscope_runner.workflow.coordinator import Candidate, interrupt
from memscope_runner.workflow.planning import Plan
from memscope_runner.workflow.review import evaluate

from benchmarks.repair.replay import replay_original
from benchmarks.repair.treatment import freeze, prepare_treatment
from benchmarks.runner.deployment import Deployment, Journal, process
from benchmarks.runner.image import build_agent_image


@dataclass(frozen=True)
class Offer:
    """An exact, published comparison awaiting a decision on its own copy."""

    reference: Row
    target_id: str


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


@dataclass(frozen=True)
class Verification:
    """Prepare all offers before waiting for any individual browser decision."""

    deployment: Deployment
    owner: Journal
    root: Path
    namespace: str = ""

    def run(
        self,
        candidates: list[Candidate],
        *,
        on_verified: Callable[[Row, Path], None],
        between_decisions: Callable[[], None],
    ) -> None:
        """Each eligible Finding has its own two copies and stopped target."""
        offers = []
        for number, candidate in enumerate(candidates, 1):
            branch = replace(
                self, root=candidate.directory, namespace=f"f{number}_"
            )
            try:
                branch.compare(self.root, candidate.plan)
                offer = branch.offer()
                offers.append((branch, candidate.plan.finding, offer))
            except Exception as error:
                if not isinstance(failure_cause(error), ComparisonOutcome):
                    interrupt(branch.owner, branch.root)
                branch.failed(error, stage="comparison_error")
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
                else:
                    if verdict:
                        on_verified(finding, branch.root)
                offers.remove((branch, finding, offer))
            between_decisions()
            if offers:
                time.sleep(0.8)

    def progress(self, stage: str, message: str) -> None:
        """Keep local diagnostics separate from the public experiment record."""
        print(f"{self.namespace.rstrip('_')} · {stage} · {message}", flush=True)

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
                comparison = self.root / "pair/verification.json"
                if stage == "compare" and comparison.is_file():
                    report = read(comparison)
                    if report.get("failure") is None and report.get(
                        "verification"
                    ):
                        stops = items(record(report["verification"])["stops"])
                        raise ComparisonOutcome(
                            "not_verified",
                            ", ".join(map(text, stops)),
                        )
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

    def compare(self, intake: Path, plan: Plan) -> None:
        """Freeze the proposal before either original or regression probe can run."""
        self.progress(
            "compare",
            "Testing the affected task and a normal task on two isolated copies",
        )
        frozen = freeze(plan, intake)
        if frozen["original_task"] is not None:
            original = record(frozen["original_task"])
            historical = self.deployment.journal(self.namespace + "historical")
            with TemporaryDirectory(
                prefix="recorded-benchmark-task-"
            ) as folder:
                replay_original(
                    original,
                    record(frozen["inventory"]),
                    Path(text(frozen["origin"])) / "native",
                    build_agent_image(Path(folder)),
                    historical.attempt,
                    self.root / "exact-replay",
                )
            if original["requires_dependency_replay"]:
                interrupt(self.owner, self.root)
                raise ComparisonOutcome(
                    "original_replayed",
                    "The historical task and its effects were reproduced. A repair needs an independently admissible counterfactual for those dependencies.",
                )
        edit = self.deployment.journal(self.namespace + "edit")
        with edit.owner():
            prepare_treatment(self.root, edit.attempt, 8080, frozen)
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

        if not (pair / "publication.json").exists():
            raise Stopped("No approved comparison was published.")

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
                f"Isolated target · finding {self.namespace[1:-1]} copy",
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

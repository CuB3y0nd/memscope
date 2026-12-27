"""Review actual submitted memories for the enrolled Memory Usage check."""

from pathlib import Path
from threading import Event

from memscope_runner.fields import items, record, text
from memscope_runner.worker import WORKER, check, read, save_private, settle
from memscope_runner.workflow import Owner, Row
from memscope_runner.workflow.review import assess_usage_requests

_BATCH_SIZE = 8
_COALESCE_SECONDS = 3


def _review_unavailable(report: Path) -> Row:
    """Resolve the registered check without inventing a semantic verdict."""
    pending = record(read(report)["pending"])
    return {
        "request_sha256": text(pending["request_sha256"]),
        "decisions": [
            {
                "holds": None,
                "witnesses": [],
                "basis": "The independent reviewer did not return a usable decision.",
            }
        ],
    }


def _publish_violation(decision: Row) -> Row:
    """Share the independent reasons for a violated Memory Usage check."""
    reason = None
    highlights = None
    verified = []
    for raw in items(decision["decisions"]):
        item = record(raw)
        if item["holds"] is False and reason is None:
            reason = text(item["basis"])
            highlights = item.get("usage_highlights")
        verified.append(
            {
                key: value
                for key, value in item.items()
                if key != "usage_highlights"
            }
        )
    if reason is None:
        return {**decision, "decisions": verified}
    publication: Row = {
        "reason": reason,
        "write_excerpt": None,
        "source_excerpt": None,
    }
    if highlights is not None:
        publication["usage"] = highlights
    return {**decision, "decisions": verified, "publication": publication}


class UsageReview:
    """Drain only pending context checks admitted by Core for this approval."""

    def __init__(self, owner: Owner, root: Path, approval: Row) -> None:
        """Pin the approved question and reject another check family."""
        self.owner = owner
        self.root = root
        self.approval = approval
        explanation = owner.api(
            f"checks/approvals/{approval['id']}/{approval['revision']}"
        )
        if explanation["preset"] != "memory_usage":
            raise ValueError("This worker requires a Memory Usage check")
        self.statement = text(explanation["statement"])
        self.results: list[Row] = []

    def _pending(self) -> list[Row]:
        """Select unsettled jobs from the exact enrolled approval."""
        queue = self.owner.api("checks/pending")
        return [
            item
            for item in map(record, items(queue["items"]))
            if item["check"] == self.approval and item.get("check_id") is None
        ]

    def due(self) -> bool:
        """Coalesce short bursts without delaying a sparse stream indefinitely."""
        waiting = self._pending()
        return len(waiting) >= _BATCH_SIZE or any(
            int(text(item["age_seconds"])) >= _COALESCE_SECONDS
            for item in waiting
        )

    def _open(self, subject: Row) -> tuple[str, Path]:
        """Freeze one Core-admitted semantic request for blind review."""
        preview = self.owner.api(
            "checks/prepare", {"check": self.approval, "subject": subject}
        )
        registration = record(preview["registration"])
        if registration["status"] != "pending":
            raise ValueError("The Memory Usage subject is no longer pending")
        job = text(registration["job_id"])
        pending = check(WORKER, "pending", job, database=self.owner.database)
        if pending["check"] != self.approval or pending["subject"] != subject:
            raise ValueError("Pending Memory Usage evidence does not match")
        (request,) = map(record, items(pending["requests"]))
        if (
            request["kind"] != "satisfies"
            or request["criterion"] != self.statement
        ):
            raise ValueError("Unexpected Memory Usage review operands")
        path = self.root / f"usage-{job}.json"
        save_private(path, {"pending": pending})
        return job, path

    def _settle(self, item: Row, job: str, decision: Row) -> None:
        """Commit one terminal review result before exposing another failure."""
        result = settle(
            WORKER,
            job,
            _publish_violation(decision),
            self.root / f"usage-result-{job}.json",
            database=self.owner.database,
        )
        if result["subject"] != item["subject"]:
            raise ValueError(
                "Journal returned a different Memory Usage subject"
            )
        self.results.append({"outcome": result["outcome"]})

    def drain(self, *, cancel: Event) -> int:
        """Review one bounded batch and settle each original job independently."""
        jobs: list[str] = []
        reports: list[Path] = []
        pending = self._pending()[:_BATCH_SIZE]
        for item in pending:
            if cancel.is_set():
                return 0
            job, report = self._open(record(item["subject"]))
            jobs.append(job)
            reports.append(report)
        if not jobs:
            return 0
        try:
            decisions = assess_usage_requests(
                self.owner,
                self.root,
                {"kind": "screening", "jobs": jobs},
                tuple(reports),
            )
        except Exception:
            for item, job, report in zip(pending, jobs, reports, strict=True):
                self._settle(item, job, _review_unavailable(report))
            raise
        for item, job, decision in zip(pending, jobs, decisions, strict=True):
            self._settle(item, job, decision)
        return len(jobs)

    def monitor(self, done: Event, cancel: Event) -> None:
        """Keep review asynchronous and drain admitted work after input closes."""
        while not cancel.is_set():
            settled = (
                self.drain(cancel=cancel) if done.is_set() or self.due() else 0
            )
            if done.is_set() and not settled and not self._pending():
                save_private(
                    self.root / "coverage.json", {"checked": self.results}
                )
                return
            if not settled:
                if done.is_set():
                    cancel.wait(1)
                else:
                    done.wait(1)

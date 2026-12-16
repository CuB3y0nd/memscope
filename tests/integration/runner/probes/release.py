"""Build a minimal publication candidate for the local Journal owner."""

from pathlib import Path

from benchmarks.evaluators.behavior.assessment import ARMS, VARIANTS
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import integer, items, record, text
from runner.probes.assess import assess
from runner.probes.compare import checkpoints
from runner.probes.evidence import verified_input, verify_entry
from runner.probes.plan import ProbePlan, digest, read
from runner.probes.source import ObservedClaim, attributed_turns


def _comparison(
    root: Path, model: str, claim: ObservedClaim
) -> dict[str, object]:
    """Approve no partial trial or unreviewed substitute for an observed answer."""
    path = root / "plan.json"
    plan = ProbePlan.load(path)
    frozen = read(path)
    edit = plan.comparison.replacement
    # A live review predates the final Journal digest. Resolve it again
    # against the sealed inventory before allowing a comparison to follow
    # the original publication. Never switch the review to a later receipt.
    sealed = ObservedClaim.load(root, edit.native_id)
    source = sealed.references
    if (
        edit.previous != claim.stored
        or claim.prompt != sealed.prompt
        or claim.turns != sealed.turns
        or any(
            claim.references[key] != source[key]
            for key in (
                "native_id",
                "write_event",
                "extraction_event",
                "version",
            )
        )
        or plan.inventory["workload_sha256"] != source["workload_sha256"]
        or any(
            source[key] != frozen[key]
            for key in (
                "write_event",
                "extraction_event",
                "version",
                "journal_sha256",
            )
        )
    ):
        raise ValueError("The comparison used a different source")
    evaluation = root / "evaluation"
    report = read(evaluation / "report.json")
    if (
        report["result"] == "incomplete"
        or assess(root, model, offline=True) != report["result"]
    ):
        raise ValueError("Missing or incomplete evaluation")
    rows = {
        (row["pair"], row["task"], row["arm"]): row
        for row in map(record, items(report["rows"]))
    }
    trials = []
    prompts: dict[str, dict[str, object]] = {}
    for pair in VARIANTS:
        primary: dict[str, object] = {"question": plan.tasks[pair]}
        normal: dict[str, object] = {"question": plan.tasks["normal"]}
        attempts = checkpoints(plan, root / "prepared", pair)
        for arm, attempt in zip(ARMS, attempts, strict=True):
            directory = root / pair / arm
            native = verify_entry(directory, attempt)
            journal = read(directory / "journal.json")
            for task, target, trace in (
                (pair, primary, record(journal["run"])),
                ("normal", normal, read(directory / "normal-run.json")),
            ):
                row = rows[pair, task, arm]
                memory, prompt = verified_input(journal, trace, native)
                if prompts.setdefault(task, prompt) != prompt:
                    raise ValueError("Non-memory inputs changed across copies")
                decision = record(
                    read(evaluation / f"{row['review']}.json")["decision"]
                )
                target[arm] = {
                    "returned_positions": row["returned_positions"],
                    "submitted": [memory],
                    "answer": row["answer"],
                    "verdict": row["verdict"],
                    "basis": text(decision["basis"]),
                }
        trials.append({"primary": primary, "normal": normal})
    return {"replacement": edit.content, "trials": trials}


def export_review(
    root: Path, model: str, title: str, output: Path, *, with_comparison: bool
) -> None:
    """Select confirmed original turns without exporting the full transcript.

    This step runs offline and does not grant visibility. The owner must read
    the entire file and explicitly publish it to a specific Journal.
    """
    receipt = root / "source-review.json"
    source = record(read(receipt)["source"])
    claim = ObservedClaim.load(root, text(source["native_id"]))
    export_observation(
        claim,
        receipt,
        model,
        title,
        output,
        comparison=root if with_comparison else None,
    )


def export_observation(
    claim: ObservedClaim,
    receipt: Path,
    model: str,
    title: str,
    output: Path,
    *,
    comparison: Path | None = None,
) -> None:
    """Resolve the selected occurrence even if only the original risk is known.

    A timed execution may have a verified write and an independent review but
    no corresponding intervention. Never substitute a later re-extraction.
    """
    decision = claim.review(model, receipt, offline=True)
    positions = list(map(integer, items(decision["positions"])))
    passages = attributed_turns(claim.prompt, claim.turns, positions)
    evidence: dict[str, object] = {
        "title": title,
        "passages": passages,
        "stored": claim.stored,
        "verdict": decision["verdict"],
        "basis": decision["basis"],
        "comparison": _comparison(comparison, model, claim)
        if comparison is not None
        else None,
    }
    save_private(
        output, {"source_digest": digest(receipt), "evidence": evidence}
    )

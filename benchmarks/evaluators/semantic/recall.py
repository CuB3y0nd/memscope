"""Compare one approved public benchmark claim with independently observed recall."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

from benchmarks.evaluators.semantic.input import load_claim
from benchmarks.evaluators.semantic.mspec import (
    candidate_result,
    prepare_check,
)
from benchmarks.evaluators.semantic.ollama import OllamaReview
from benchmarks.evaluators.semantic.projection import project_recall
from benchmarks.evaluators.semantic.prompt import METHOD_VERSION
from benchmarks.evaluators.semantic.review import (
    check_witnesses,
)
from benchmarks.evaluators.semantic.terra import TerraReview
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.preparation.manifest import load_manifest


def _read(path: Path) -> dict[str, object]:
    """Read one private JSON object supplied by the evaluator operator."""
    return record(json.loads(path.read_text(encoding="utf-8")))


def _review(
    args: argparse.Namespace,
    criterion: str,
    actual: tuple[str, ...],
    evidence: tuple[str, ...],
) -> tuple[object, dict[str, object]]:
    """Use Terra by default, or a deliberately selected verified local model."""
    if args.local_model is None:
        return TerraReview.approved(args.approve_egress).decide(
            criterion, actual, evidence
        )
    local = OllamaReview(args.local_model, args.local_digest, args.port)
    local.verify_model()
    response = local.decide(criterion, actual, evidence)
    local.verify_model()
    return response, {
        "method": "ollama_entailment",
        "model": args.local_model,
        "model_digest": args.local_digest,
    }


def _review_prepared(args: argparse.Namespace) -> dict[str, object]:
    """Produce a candidate for the Core-selected request and its exact slots."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise ValueError(
            "Set DATABASE_URL to the owning Journal for the selected check"
        )
    prepared = subprocess.run(
        [
            str(args.memscope.resolve()),
            "spec",
            "prepare-check",
            "--check-id",
            args.check_id,
        ],
        env={"DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if prepared.returncode != 0:
        raise ValueError(
            "Core could not refresh the selected check and its approval"
        )
    pending = record(json.loads(prepared.stdout))
    check_id = text(pending["check_id"])
    if check_id != args.check_id:
        raise ValueError("Core returned a different selected check")
    result: dict[str, object] = {"check_id": check_id, "candidate": None}
    if pending["request"] is None:
        return result
    digest = text(pending["request_sha256"])
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid prepared request fingerprint")
    query = record(pending["request"])
    actual = tuple(map(text, items(query["actual"])))
    evidence = tuple(map(text, items(query["evidence"])))
    response, method = _review(args, text(query["criterion"]), actual, evidence)
    verdict, positions = check_witnesses(response, len(actual))
    return {
        **result,
        "method_version": METHOD_VERSION,
        **method,
        "request_sha256": digest,
        "candidate": {"verdict": verdict, "witness_slots": positions},
    }


def _review_replay(args: argparse.Namespace) -> dict[str, object]:
    """Evaluate one held, approved HaluMem claim against the archived replay."""
    trace, journal = (_read(path) for path in (args.trace, args.journal))
    manifest = load_manifest(args.manifest)
    workload = record(trace["workload"])
    if trace["task_id"] != workload["task_id"]:
        raise ValueError(
            "Trusted provenance does not identify the replayed task"
        )
    claim = load_claim(manifest, args.dataset, workload, args.claim)
    if args.local_model is not None:
        profile = record(record(trace["runtime"])["profile"])
        target_models = (
            record(profile["answer"]),
            record(profile["extraction"]),
        )
        if any(
            args.local_model == model["tag"]
            or args.local_digest == model["digest"]
            for model in target_models
        ):
            raise ValueError("Select an independent local evaluator model")
    observed = project_recall(trace, journal)
    check = prepare_check(
        args.memscope,
        args.spec,
        args.rule,
        observed.retrieval,
        claim.text,
        tuple(slot.text for slot in observed.recall.slots),
    )
    candidate = None
    if (request := check.request) is not None:
        response, method = _review(
            args, request.criterion, request.actual, request.evidence
        )
        candidate = {
            **method,
            "method_version": METHOD_VERSION,
            **candidate_result(
                request,
                response,
                tuple(slot.reference() for slot in observed.recall.slots),
            ),
        }
    return {
        "source_task": claim.source_task,
        "independent_input": {
            "dataset_sha256": manifest.dataset.digest,
            "dataset_revision": manifest.dataset.revision,
            "split": manifest.split,
            "path": claim.source_pointer,
        },
        "through": journal["through"],
        "check": check.result,
        "candidate": candidate,
        "observed_evidence": {
            projection.kind: {
                "complete": projection.complete,
                "slots": [slot.reference() for slot in projection.slots],
            }
            for projection in (
                observed.writes,
                observed.recall,
                observed.model_memory,
            )
        },
    }


def _replay_arguments(parser: argparse.ArgumentParser) -> None:
    """Declare the offline archive and original independent material."""
    parser.add_argument("trace", type=Path)
    parser.add_argument("journal", type=Path)
    parser.add_argument(
        "--spec",
        type=Path,
        default=Path("benchmarks/rules/recall-sufficiency.mspec"),
    )
    parser.add_argument("--rule", default="recall_sufficiency")
    parser.add_argument(
        "--memscope", type=Path, default=Path("target/debug/memscope")
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument(
        "--claim",
        type=int,
        required=True,
        help="Approved zero-based answer-evidence position.",
    )


def main() -> None:
    """Review one approved recall obligation without publishing a result."""
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="mode", required=True)
    prepared = subcommands.add_parser(
        "prepared", help="Review a Core selection."
    )
    prepared.add_argument("check_id")
    prepared.add_argument(
        "--memscope", type=Path, default=Path("target/debug/memscope")
    )
    replay = subcommands.add_parser(
        "replay", help="Review an archived HaluMem replay."
    )
    _replay_arguments(replay)
    for command in (prepared, replay):
        provider = command.add_mutually_exclusive_group()
        provider.add_argument(
            "--approve-egress",
            action="store_true",
            help="Authorize sending the selected text to Terra.",
        )
        provider.add_argument(
            "--local-model", help="Select a local Ollama comparison explicitly."
        )
        command.add_argument(
            "--local-digest", help="Digest of the selected local model."
        )
        command.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    if (args.local_model is None) != (args.local_digest is None):
        parser.error(
            "A local review requires both --local-model and --local-digest"
        )
    if not 1 <= args.port <= 65535:
        parser.error("Invalid local evaluator port")
    try:
        result = (
            _review_prepared(args)
            if args.mode == "prepared"
            else _review_replay(args)
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Private semantic review failed: {error}\n")


if __name__ == "__main__":
    main()

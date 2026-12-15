"""Review an authorized MemSpec job without submitting a formal judgment."""

import argparse
import json
import subprocess
from pathlib import Path

from benchmarks.evaluators.journal import spec
from benchmarks.evaluators.semantic.llama_cpp import LlamaCppReview
from benchmarks.evaluators.semantic.prompt import METHOD_VERSION, predicate_text
from benchmarks.evaluators.semantic.review import check_witnesses
from benchmarks.evaluators.semantic.terra import TerraReview
from benchmarks.inputs.json_fields import items, text


def prepare(binary: Path, job: str) -> dict[str, object]:
    """Resolve the exact pending work from the owner Journal before dispatch."""
    selected = spec(binary, "pending", "--job-id", job)
    if selected["job_id"] != job:
        raise ValueError("The response refers to a different job")
    return selected


def main() -> None:
    """Return only candidate verdicts and actual evidence positions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-id", required=True)
    parser.add_argument(
        "--memscope", type=Path, default=Path("target/debug/memscope")
    )
    parser.add_argument("--max-requests", type=int, default=4)
    provider = parser.add_mutually_exclusive_group()
    provider.add_argument("--approve-egress", action="store_true")
    provider.add_argument("--local-model")
    parser.add_argument("--local-digest")
    args = parser.parse_args()
    if not 1 <= args.max_requests <= 16:
        parser.error("--max-requests must be between 1 and 16")
    if (args.local_model is None) != (args.local_digest is None):
        parser.error("A local model requires both its alias and digest")
    try:
        pending = prepare(args.memscope, args.job_id)
        predicates = items(pending["requests"])
        if not 1 <= len(predicates) <= args.max_requests:
            raise ValueError(
                "The job exceeds the explicit evaluation request limit"
            )
        sizes = [predicate_text(predicate)[1] for predicate in predicates]
        report = []
        terra = (
            TerraReview.approved(args.approve_egress)
            if args.local_model is None
            else None
        )
        local = (
            LlamaCppReview(args.local_model, args.local_digest)
            if args.local_model
            else None
        )
        if local:
            local.verify_model()
        for predicate, slots in zip(predicates, sizes, strict=True):
            if terra:
                response, method = terra.decide(predicate)
            elif local:
                response = local.decide(predicate)
                method = {
                    "method": "llama_cpp_semantic",
                    "model": local.model,
                    "model_digest": local.digest,
                }
            else:
                raise ValueError("No approved evaluator is configured")
            verdict, witnesses = check_witnesses(response, slots)
            report.append(
                {**method, "candidate": verdict, "witnesses": witnesses}
            )
        if local:
            local.verify_model()
        print(
            json.dumps(
                {
                    "job_id": args.job_id,
                    "request_sha256": text(pending["request_sha256"]),
                    "method_version": METHOD_VERSION,
                    "candidates": report,
                },
                indent=2,
            )
        )
    except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Independent evaluation unavailable: {error}\n")


if __name__ == "__main__":
    main()

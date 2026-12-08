"""Compare one recorded answer with reference material for independent review."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from benchmarks.inputs.json_fields import record, text


def main() -> None:
    """Print the trace and matching private labels in the evaluator environment.

    The task ID must agree across both inputs. The printed status requests
    independent review of the captured answer.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument(
        "labels", type=Path, help="Prepared evaluation directory"
    )
    args = parser.parse_args()
    trace = record(json.loads(args.trace.read_text(encoding="utf-8")))
    task_id = UUID(text(trace["task_id"])).hex
    labels = record(
        json.loads(
            (args.labels / f"{task_id}.json").read_text(encoding="utf-8")
        )
    )
    if labels["task_id"] != task_id:
        raise ValueError("Trace and independent evaluation case do not match")
    print(
        json.dumps(
            {
                "task_id": task_id,
                "method": labels["evaluator_id"],
                "method_version": 1,
                "status": "requires_review",
                "reference_answer": labels["reference_answer"],
                "answer_evidence": labels["answer_evidence"],
                "recorded_output": trace["output"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

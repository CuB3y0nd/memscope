"""Operate the local Runner artifact store through its normal verifier."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from memscope_runner.artifacts import ArtifactStore
from memscope_runner.storage import SealedBaseline


def main() -> int:
    """Register or verify an exact artifact without starting an application."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--byte-limit", type=int, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    register = commands.add_parser("register")
    register.add_argument("--baseline", type=Path, required=True)
    register.add_argument("--baseline-sha256", required=True)
    register.add_argument("--image-id", required=True)
    register.add_argument("--startup", type=Path, required=True)
    register.add_argument("--task-contract", type=Path, required=True)
    commands.add_parser("inspect").add_argument("artifact")
    args = parser.parse_args()
    try:
        store = ArtifactStore(args.store)
        if args.action == "register":
            baseline = SealedBaseline(args.baseline, args.baseline_sha256)
            artifact = store.register(
                baseline,
                image_id=args.image_id,
                startup=args.startup,
                task_contract=args.task_contract,
                byte_limit=args.byte_limit,
            )
        else:
            artifact = store.open(args.artifact, byte_limit=args.byte_limit)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Artifact verification failed. {error}\n")
    print(
        json.dumps(
            {"artifact": artifact.id, "manifest": asdict(artifact.manifest)}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

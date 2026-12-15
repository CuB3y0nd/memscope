"""Prepare and independently assess a local prospective comparison."""

import argparse
from pathlib import Path

from benchmarks.evaluators.behavior.probes import propose
from benchmarks.inputs.json_fields import text
from benchmarks.loaders.halumem import history_rows, load_history
from benchmarks.preparation.export import export_case
from benchmarks.preparation.manifest import load_manifest
from benchmarks.preparation.selection import verified_dataset
from runner.probes.assess import assess
from runner.probes.plan import freeze, read


def _prefix(
    directory: Path, ordinal: int, sessions: int, manifest: Path
) -> Path:
    """Select a complete HaluMem prefix, without a QA task or labels.

    The source manifest identifies the exact dataset. As in the integrity
    scan, its QA task selection does not apply to ingestion-only histories.
    """
    source = load_manifest(manifest)
    if source.format != "halumem" or source.split != "development":
        raise ValueError("Choose a HaluMem development source")
    with verified_dataset(
        source, Path("benchmarks/data") / source.file
    ) as data:
        for index, (key, row) in enumerate(history_rows(data), 1):
            if index == ordinal:
                history = load_history(source.dataset, key, row, sessions)
                directory.mkdir(mode=0o700)
                return export_case(directory, source, history, None, None).input
    raise ValueError("History number outside the pinned dataset")


def main() -> None:
    """Keep local preparation separate from explicit subscription calls."""
    parser = argparse.ArgumentParser(
        prog="./scripts/check runner probe", description=__doc__
    )
    commands = parser.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser(
        "prepare", help="Export a history without QA labels"
    )
    prepare.add_argument(
        "--history", type=int, required=True, help="One-based file position"
    )
    prepare.add_argument("--sessions", type=int, required=True)
    prepare.add_argument(
        "--manifest",
        type=Path,
        default=Path("benchmarks/manifests/dev-halumem-integrity.json"),
    )
    questions = commands.add_parser(
        "questions",
        help="Send only the allowed topic and background for neutral task design",
    )
    questions.add_argument("--topic", required=True)
    questions.add_argument("--background", required=True)
    questions.add_argument("--model", required=True)
    admit = commands.add_parser(
        "freeze", help="Bind one reviewed edit and rubric"
    )
    admit.add_argument("--proposal", required=True, type=Path)
    judge = commands.add_parser(
        "assess",
        help="Send the approved dialogue, criteria and blind answers for review",
    )
    judge.add_argument("--model", required=True)
    judge.add_argument(
        "--offline",
        action="store_true",
        help="Recheck evidence using only retained decisions, with no model calls",
    )
    for command in (prepare, questions, admit, judge):
        command.add_argument("directory", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    if args.action == "prepare":
        print(_prefix(root, args.history, args.sessions, args.manifest))
    elif args.action == "questions":
        if (root / "plan.json").exists():
            parser.error("A frozen trial cannot change its questions")
        for question in propose(
            args.topic, args.background, args.model, root / "probes"
        ):
            print(question)
    elif args.action == "freeze":
        edit = read(args.proposal)
        (workload,) = root.glob("*/input.json")
        print(
            freeze(
                root,
                workload,
                text(edit["native_id"]),
                text(edit["content"]),
                text(edit["rubric"]),
            )
        )
    else:
        print(assess(root, args.model, offline=args.offline))


if __name__ == "__main__":
    main()

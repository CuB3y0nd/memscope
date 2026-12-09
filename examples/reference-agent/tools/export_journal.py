"""Retain a replay's Journal evidence before disposing of its database."""

import argparse
import json
import os
import sys
from pathlib import Path

from journal_evidence import journal_reader, optional_run, save_journal


def main() -> None:
    """Use the launcher registration and any available trace to export evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "registration", type=Path, help="Private replay registration."
    )
    parser.add_argument(
        "trace", type=Path, help="Target trace path, if available."
    )
    parser.add_argument("output", type=Path, help="New evidence output file.")
    parser.add_argument(
        "--port", type=int, required=True, help="Loopback Journal port."
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    capture = json.loads(args.registration.read_text(encoding="utf-8"))
    backend = capture["backend"]["id"]
    execution = capture["execution"]["id"]
    get = journal_reader(args.port, os.environ["MEMSCOPE_READ_TOKEN"])

    run = None
    try:
        trace = json.loads(args.trace.read_text(encoding="utf-8"))
    except FileNotFoundError:
        trace = None
    except json.JSONDecodeError, UnicodeDecodeError:
        print(
            "Incomplete Target trace. Saving committed Journal events.",
            file=sys.stderr,
        )
        trace = None
    if trace is not None:
        if (trace["backend_source_id"], trace["execution_source_id"]) != (
            backend,
            execution,
        ):
            parser.error("Trace registration differs from the active replay")
        run = optional_run(get, f"runs/{execution}/{trace['run_id']}")
    try:
        save_journal(get, backend, execution, run, args.output)
    except FileExistsError:
        parser.error("Journal output already exists. Choose a new file.")


if __name__ == "__main__":
    main()

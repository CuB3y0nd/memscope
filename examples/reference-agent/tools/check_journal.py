"""Verify the new replay listener before admitting a workload."""

import argparse
import os
from pathlib import Path

from journal_evidence import journal_reader, replay_sources


def main() -> None:
    """Require both provisioned sources via the replay's authenticated reader."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "registration", type=Path, help="Private replay registration."
    )
    parser.add_argument(
        "--port", required=True, type=int, help="Loopback Journal port."
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        expected = replay_sources(args.registration)
        get = journal_reader(args.port, os.environ["MEMSCOPE_READ_TOKEN"])
        sources = get("settings").get("capture_sources")
    except OSError, KeyError, ValueError:
        parser.exit(
            1, "Could not verify the replay Journal with its read token.\n"
        )
    if (
        not isinstance(sources, dict)
        or (
            sources.get("backend_source_id"),
            sources.get("execution_source_id"),
        )
        != expected
    ):
        parser.exit(1, "Replay Journal source registration does not match.\n")


if __name__ == "__main__":
    main()

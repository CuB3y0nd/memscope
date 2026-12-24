"""Limit each restored task to the SDK grants for its disposable Journal."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from memscope_runner.fields import record

from benchmarks.runner.evidence import (
    JournalExport,
    ReadResource,
    journal_reader,
    save_journal,
)
from benchmarks.runner.restored.capture_socket import capture_gateway


@dataclass(frozen=True)
class AttemptJournal:
    """A private loopback origin and its distinct read and capture grants."""

    origin: str
    read_token: str = field(repr=False)
    capture: dict[str, Any] = field(repr=False)

    @classmethod
    def from_environment(cls) -> "AttemptJournal":
        """Load the owner-selected Journal without importing test fixtures."""
        return cls(
            os.environ["MEMSCOPE_URL"],
            os.environ["MEMSCOPE_READ_TOKEN"],
            json.loads(Path("memscope-capture.json").read_bytes()),
        )

    @property
    def port(self) -> int:
        """Require the attempt's exact loopback origin before using a grant."""
        port = urlsplit(self.origin).port
        if port is None or self.origin != f"http://127.0.0.1:{port}":
            raise ValueError("Expected a disposable loopback Journal")
        return port

    def reader(self) -> ReadResource:
        """Read from the attempt's own authorized Journal without touching the Target."""
        return journal_reader(self.port, self.read_token)

    def export(
        self, output: Path, *, run_id: str | None = None
    ) -> JournalExport:
        """Retain authorized evidence at a single fixed Journal position."""
        return save_journal(
            self.reader(),
            self.capture["backend"]["id"],
            self.capture["execution"]["id"],
            run_id,
            output,
        )

    def require_drained(self, reports: dict[str, object]) -> None:
        """Require loss-free completion claims from both registered producers."""
        sources = {
            self.capture[role]["id"] for role in ("backend", "execution")
        }
        if set(reports) != sources or any(
            report["delivery"] != "drained"
            or report["earlier_epochs_omitted"] is not False
            or any(
                report[key] != "0"
                for key in ("known_lost", "unconfirmed", "unsettled")
            )
            for report in map(record, reports.values())
        ):
            raise ValueError(
                "The registered producers did not report a loss-free drain"
            )

    @contextmanager
    def guest_capture(self, scratch: Path) -> Iterator[Path]:
        """Expose only the attempt's SDK grant while the isolated guest runs.

        Each worker launches one guest at a time in a private process.
        Docker inherits the SDK token by name. Read and owner credentials
        stay out of the child environment and the command line.
        """
        authorized = frozenset(
            f"Bearer {self.capture[role]['ingest_token']}"
            for role in ("backend", "execution")
        )
        key = "MEMSCOPE_SDK_TOKEN"
        previous = os.environ.get(key)
        with capture_gateway(
            scratch,
            self.port,
            authorized,
            f"Bearer {self.capture['sdk']['token']}",
        ) as capture:
            os.environ[key] = self.capture["sdk"]["token"]
            try:
                yield capture
            finally:
                if previous is None:
                    del os.environ[key]
                else:
                    os.environ[key] = previous


def comparison_journals() -> tuple[AttemptJournal, AttemptJournal]:
    """Require distinct configured sources and credentials for the two arms."""
    first = AttemptJournal.from_environment()
    second = AttemptJournal(
        os.environ["MEMSCOPE_RESTORED_URL"],
        os.environ["MEMSCOPE_RESTORED_READ_TOKEN"],
        json.loads(Path("restored-capture.json").read_bytes()),
    )
    sources = [
        journal.capture[role]
        for journal in (first, second)
        for role in ("backend", "execution")
    ]
    tokens = [grant["ingest_token"] for grant in sources] + [
        value
        for j in (first, second)
        for value in (j.read_token, j.capture["sdk"]["token"])
    ]
    if (
        first.port == second.port
        or len({s["id"] for s in sources}) != 4
        or len(set(tokens)) != len(tokens)
        or not all(tokens)
    ):
        raise ValueError(
            "Comparison arms must not share an endpoint, identity or grant"
        )
    return first, second

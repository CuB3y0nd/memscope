"""Limit each restored task to the SDK grants for its disposable Journal."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from urllib.parse import urlsplit

from httpx import Client

from benchmarks.inputs.json_fields import record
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

    def pending_registration(
        self, approval: dict[str, object], subject: dict[str, object]
    ) -> dict[str, object]:
        """Observe admission without submitting the check on the worker's behalf."""
        deadline = monotonic() + 8
        with Client(
            base_url=f"http://127.0.0.1:{self.port}/v1/", trust_env=False
        ) as client:
            while True:
                response = client.post(
                    "checks/prepare",
                    headers={"Authorization": f"Bearer {self.read_token}"},
                    json={"check": approval, "subject": subject},
                )
                response.raise_for_status()
                registration = record(response.json())["registration"]
                if registration is not None:
                    receipt = record(registration)
                    if receipt["status"] != "pending":
                        raise ValueError(
                            "This write did not reach independent review"
                        )
                    return receipt
                if monotonic() >= deadline:
                    raise TimeoutError("No automatic registration observed")
                sleep(0.1)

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

"""Check planned memory use against the owner's in-process protection index."""

import hashlib
import json
import os
import socket
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from time import monotonic, time
from typing import Literal, TypedDict

from memscope.capture.evidence.fields import bounded_text
from memscope.capture.evidence.types import NativeRevision

_MAX_FRAME_BYTES = 2 * 1024 * 1024
_MAX_LEASE_SECONDS = 1.0


class FindingReference(TypedDict):
    """A public Finding revision published by the trusted owner."""

    id: str
    revision: str


class HeldReply(TypedDict):
    """Application-facing status with optional authorized references."""

    status: Literal["memory_review_pending", "memory_review_unavailable"]
    findings: list[FindingReference]


class MemoryUsePaused(Exception):
    """A protected context stopped before application execution.

    Catch this at the task boundary to render a local response. The exception
    text is suitable for users. The references are for authorized diagnostics.
    """

    def __init__(self, findings: list[FindingReference] | None = None) -> None:
        """Distinguish a confirmed match from an unavailable decision."""
        self.result: HeldReply = {
            "status": "memory_review_pending"
            if findings
            else "memory_review_unavailable",
            "findings": findings or [],
        }
        super().__init__("We couldn’t verify the information needed to answer.")


@dataclass(frozen=True, slots=True)
class PlannedRecall:
    """One already validated result slot at the application's assembly boundary."""

    source_id: str
    native_id: str
    revision: NativeRevision | None
    text: str


type _Version = tuple[str, str]
type _Entry = tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class _Index:
    """One complete snapshot. Entries are never mutated after publication."""

    deadline: float
    backend_source: str
    execution_source: str
    native_scope: str
    scope_lifecycle: str
    entries: dict[_Version, tuple[_Entry, ...]]

    def decide(
        self, execution_source: str, recalls: list[PlannedRecall]
    ) -> None:
        """Verify scope and exact version with no I/O or synchronization wait."""
        if (
            execution_source != self.execution_source
            or monotonic() >= self.deadline
        ):
            raise MemoryUsePaused()
        findings: dict[tuple[str, str], FindingReference] = {}
        uncertain = False
        for recall in recalls:
            revision = recall.revision
            if (
                recall.source_id != self.backend_source
                or revision is None
                or revision["native_scope"] != self.native_scope
                or revision["scope_lifecycle"] != self.scope_lifecycle
            ):
                uncertain = True
                continue
            entries = self.entries.get((recall.native_id, revision["position"]))
            if entries is None:
                continue
            actual = hashlib.sha256(recall.text.encode()).hexdigest()
            for digest, identity, number in entries:
                if digest == actual:
                    findings[(identity, number)] = {
                        "id": identity,
                        "revision": number,
                    }
                else:
                    uncertain = True
        if findings:
            raise MemoryUsePaused(list(findings.values()))
        if uncertain:
            raise MemoryUsePaused()


class Protection:
    """Subscribe in the background and atomically replace the local index."""

    def __init__(self, path: Path) -> None:
        """Start the background subscription to the trusted local publisher."""
        self._path = path
        self._index: _Index | None = None
        self._ready = Event()
        self._stopped = Event()
        self._thread = Thread(target=self._receive, daemon=True)
        self._thread.start()

    @classmethod
    def configured(cls, path: Path | None) -> Protection | None:
        """Use the explicit socket or the capability installed by the launcher."""
        if path is not None:
            return cls(path)
        supplied = os.environ.get("MEMSCOPE_PROTECTION_SOCKET")
        return cls(Path(supplied)) if supplied else None

    def wait_until_ready(self, timeout: float) -> bool:
        """Allow deployment startup to await its first valid index explicitly."""
        self._ready.wait(timeout)
        index = self._index
        return index is not None and monotonic() < index.deadline

    def check(
        self, execution_source: str, recalls: list[PlannedRecall]
    ) -> None:
        """Use one immutable local snapshot and pause immediately if it is unavailable."""
        index = self._index
        if self._stopped.is_set() or index is None:
            raise MemoryUsePaused()
        index.decide(execution_source, recalls)

    def close(self) -> None:
        """Stop subscription. The socket's read timeout bounds worker exit."""
        self._stopped.set()
        self._thread.join(timeout=1)

    def _receive(self) -> None:
        """Invalidate on disconnect and reconnect without involving any task."""
        while not self._stopped.is_set():
            try:
                with socket.socket(
                    socket.AF_UNIX, socket.SOCK_STREAM
                ) as stream:
                    stream.settimeout(0.75)
                    stream.connect(str(self._path))
                    with stream.makefile("rb") as incoming:
                        while not self._stopped.is_set():
                            line = incoming.readline(_MAX_FRAME_BYTES + 1)
                            if len(
                                line
                            ) > _MAX_FRAME_BYTES or not line.endswith(b"\n"):
                                break
                            self._index = _parse_index(json.loads(line))
                            if self._index is None:
                                self._ready.clear()
                            else:
                                self._ready.set()
            except OSError, ValueError, RecursionError:
                pass
            finally:
                self._index = None
                self._ready.clear()
            self._stopped.wait(0.1)


def _parse_index(value: object) -> _Index | None:
    """Accept one complete, fresh frame and build its exact-version table."""
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(
        rows := value.get("entries"), list
    ):
        raise ValueError("Invalid protection index")
    expiry = value.get("expires_at_ms")
    if type(expiry) is not int or not 0 < expiry < 1 << 53:
        raise ValueError("Invalid protection lease")
    remaining = expiry / 1000 - time()
    if remaining <= 0:
        return None
    deadline = monotonic() + min(_MAX_LEASE_SECONDS, remaining)
    grouped: dict[_Version, list[_Entry]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(
            finding := row.get("finding"), dict
        ):
            raise ValueError("Invalid protection entry")
        identity = _field(row.get("native_id"))
        position = _field(row.get("position"))
        digest = _field(row.get("body_sha256"))
        if len(digest) != 64 or any(
            character not in "0123456789abcdef" for character in digest
        ):
            raise ValueError("Invalid memory digest")
        grouped.setdefault((identity, position), []).append(
            (digest, _field(finding.get("id")), _field(finding.get("revision")))
        )
    return _Index(
        deadline,
        _field(value.get("backend_source")),
        _field(value.get("execution_source")),
        _field(value.get("native_scope")),
        _field(value.get("scope_lifecycle")),
        {key: tuple(entries) for key, entries in grouped.items()},
    )


def _field(value: object) -> str:
    """Reject absent, unbounded, or invalid identifiers at import."""
    if isinstance(value, str) and bounded_text(value, 128):
        return value
    raise ValueError("Invalid protection identity")

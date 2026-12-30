"""Publish a complete native generation on a leased, stopped demo target."""

import ctypes
import errno
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from memscope_runner.fields import record
from memscope_runner.storage import cold_manifest, stage_cold_state
from memscope_runner.worker import save_private

from benchmarks.runner.mem0.qdrant import COPY_BUDGET

_AT_FDCWD = -100
_RENAME_EXCHANGE = 2


def _exchange(left: Path, right: Path) -> None:
    """Exchange two directory entries in one Linux filesystem operation."""
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        raise OSError(
            errno.ENOSYS, "Atomic directory promotion unavailable"
        ) from None
    rename.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    )
    rename.restype = ctypes.c_int
    if rename(
        _AT_FDCWD,
        os.fsencode(left),
        _AT_FDCWD,
        os.fsencode(right),
        _RENAME_EXCHANGE,
    ):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _sync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _sync_tree(state: Path) -> None:
    """Persist files before parent directory entries in a cold native tree."""

    def fail(error: OSError) -> None:
        raise error

    for directory, _, files in state.walk(top_down=False, on_error=fail):
        for filename in files:
            _sync(directory / filename)
        _sync(directory)


def qualify_target_promotion(directory: Path) -> None:
    """Require the atomic exchange primitive on this target's actual filesystem."""
    with TemporaryDirectory(
        prefix="qualify-promotion-", dir=directory
    ) as scratch:
        base = Path(scratch)
        other = base / "alternate"
        other.mkdir()
        first, second = base / "state", other / "state"
        first.mkdir()
        second.mkdir()
        (first / "before").touch()
        (second / "after").touch()
        _exchange(first, second)
        if not (first / "after").is_file() or not (second / "before").is_file():
            raise ValueError(
                "The stopped target cannot exchange native generations"
            )
        _sync(other)
        _sync(base)


def _digest(contents: bytes) -> str:
    return sha256(contents).hexdigest()


@dataclass(frozen=True)
class StagedTargetState:
    """One unpublished native tree cloned from the exact stopped generation."""

    target: Path
    path: Path
    expected: bytes

    def promote(self, *, before_promote: Callable[[], None]) -> bytes:
        """Persist the intent and swap both native stores at the checked boundary.

        The caller holds the stopped-target lease and has closed the staged
        native services after checking every edit. Reauthorize the precise
        permit immediately before exchange. Keep the alternate generation
        and intent for reconciliation if completion is uncertain.
        """
        state = self.target / "state"
        manifest = cold_manifest(self.path, byte_limit=COPY_BUDGET)
        if manifest == self.expected:
            raise ValueError(
                "The staged native generation has no confirmed change"
            )

        pending = self.target / "promotion"
        pending.mkdir(mode=0o700)
        alternate = pending / "state"
        self.path.rename(alternate)
        intent = pending / "intent.json"
        save_private(
            intent,
            {"before": _digest(self.expected), "staged": _digest(manifest)},
        )
        _sync(intent)
        _sync_tree(alternate)
        _sync(pending)
        _sync(self.target)
        if cold_manifest(state, byte_limit=COPY_BUDGET) != self.expected or (
            cold_manifest(alternate, byte_limit=COPY_BUDGET) != manifest
        ):
            raise ValueError("The native state changed before promotion")
        before_promote()
        _exchange(state, alternate)
        _sync(pending)
        _sync(self.target)
        if cold_manifest(state, byte_limit=COPY_BUDGET) != manifest or (
            cold_manifest(alternate, byte_limit=COPY_BUDGET) != self.expected
        ):
            raise ValueError(
                "The native generation could not be confirmed after promotion"
            )
        return manifest


@contextmanager
def staged_target_state(
    directory: Path, *, expected_manifest_sha256: str
) -> Iterator[StagedTargetState]:
    """Prepare a bounded writable copy while the registered state stays offline.

    The caller holds the stopped-target lease. Refuse another attempt if a
    promotion intent is already present. Only the active state path is
    eligible for application recheck, after a separately recorded commit.
    """
    if (directory / "promotion").exists():
        raise ValueError("A previous native promotion requires reconciliation")
    with stage_cold_state(
        directory / "state",
        directory,
        expected_manifest_sha256=expected_manifest_sha256,
        byte_limit=COPY_BUDGET,
    ) as (copy, expected):
        yield StagedTargetState(directory, copy.directory, expected)


def promotion_state(
    directory: Path,
) -> Literal["pending", "promoted", "unknown"]:
    """Compare the two complete trees to the durable intent without swapping."""
    pending = directory / "promotion"
    try:
        intent = record(json.loads((pending / "intent.json").read_bytes()))
        active = _digest(
            cold_manifest(directory / "state", byte_limit=COPY_BUDGET)
        )
        alternate = _digest(
            cold_manifest(pending / "state", byte_limit=COPY_BUDGET)
        )
    except OSError, ValueError:
        return "unknown"
    if (active, alternate) == (intent.get("before"), intent.get("staged")):
        return "pending"
    if (active, alternate) == (intent.get("staged"), intent.get("before")):
        return "promoted"
    return "unknown"

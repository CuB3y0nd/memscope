"""Seal and clone an approved, already quiescent native storage tree."""

import errno
import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from typing import Literal

type CloneMode = Literal["auto", "reflink", "copy"]
type ActualCloneMode = Literal["reflink", "copy"]

# Linux UAPI defines this request as _IOW(0x94, 9, int).
_FICLONE = 0x40049409
_UNSUPPORTED = {errno.EOPNOTSUPP, errno.ENOTTY, errno.EXDEV, errno.ENOSYS}
_COPY = "/usr/bin/cp"


@dataclass(frozen=True)
class AttemptStorage:
    """An independent writable tree and the actual copy method used."""

    directory: Path
    mode: ActualCloneMode


@dataclass(frozen=True)
class SealedBaseline:
    """A local sealed tree pinned to its exact approved manifest digest."""

    directory: Path
    manifest_sha256: str

    def verify(self, *, byte_limit: int) -> None:
        """Verify the pinned manifest, actual tree bytes, and sealed modes."""
        self._verified_inventory(byte_limit)

    def _verified_inventory(self, byte_limit: int) -> _Inventory:
        _require_directory(self.directory, sealed=True)
        if {path.name for path in self.directory.iterdir()} != {
            "state",
            "manifest.json",
        }:
            raise ValueError("Baseline contains unapproved entries")
        inventory = _inventory(
            self.directory / "state", byte_limit, sealed=True
        )
        manifest = self.directory / "manifest.json"
        metadata = manifest.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_nlink != 1
            or metadata.st_mode & 0o222
            or metadata.st_size != len(inventory.payload)
        ):
            raise ValueError("Baseline manifest file is unavailable or mutable")
        if _digest(inventory.payload) != self.manifest_sha256 or (
            _verified_digest(manifest, metadata) != self.manifest_sha256
        ):
            raise ValueError("Baseline differs from the approved manifest")
        return inventory

    @contextmanager
    def clone(
        self,
        scratch: Path,
        *,
        byte_limit: int,
        mode: CloneMode = "auto",
        timeout: float = 300,
    ) -> Iterator[AttemptStorage]:
        """Yield a verified writable copy and clean it up after the attempt.

        The caller owns the trusted scratch directory and provisions real
        isolation and disk quotas. Data is reverified before exposure and the
        sealed baseline is checked again when the context exits. A failed
        strict reflink never triggers a second copy attempt.
        """
        inventory = self._verified_inventory(byte_limit)
        source = (self.directory / "state").resolve(strict=True)
        _require_directory(scratch)
        scratch = scratch.resolve(strict=True)
        if scratch.is_relative_to(self.directory.resolve(strict=True)):
            raise ValueError("Attempt storage must be outside the baseline")
        with _writable_attempt(
            source, scratch, inventory, byte_limit, mode, timeout
        ) as attempt:
            try:
                yield attempt
            finally:
                self.verify(byte_limit=byte_limit)


@contextmanager
def stage_cold_state(
    source: Path,
    scratch: Path,
    *,
    expected_manifest_sha256: str,
    byte_limit: int,
) -> Iterator[tuple[AttemptStorage, bytes]]:
    """Copy a registered stopped state while the owner holds exclusive access.

    Return the verified writable tree and its starting manifest. The owner
    may subsequently swap the staged path and active path. Recheck the
    original before exposing the staging copy and again before promotion.
    """
    inventory = _inventory(source, byte_limit)
    if _digest(inventory.payload) != expected_manifest_sha256:
        raise ValueError(
            "The stopped native generation differs from its registration"
        )
    _require_directory(scratch)
    source = source.resolve(strict=True)
    scratch = scratch.resolve(strict=True)
    if scratch.is_relative_to(source):
        raise ValueError("Attempt storage must be outside the stopped state")
    with _writable_attempt(
        source, scratch, inventory, byte_limit, "auto", 300
    ) as attempt:
        if _inventory(source, byte_limit).payload != inventory.payload:
            raise ValueError(
                "The stopped native generation changed during copying"
            )
        yield attempt, inventory.payload


@contextmanager
def _writable_attempt(
    source: Path,
    scratch: Path,
    inventory: "_Inventory",
    byte_limit: int,
    mode: CloneMode,
    timeout: float,
) -> Iterator[AttemptStorage]:
    """Create one writable copy and verify that it matches the source cut."""
    with TemporaryDirectory(prefix="attempt-", dir=scratch) as temporary:
        destination = Path(temporary) / "state"
        destination.mkdir(mode=0o700)
        actual = _clone_mode(source / inventory.sample, destination, mode)
        _copy_tree(source, destination, actual, timeout)
        if _inventory(destination, byte_limit).payload != inventory.payload:
            raise ValueError("Cloned state differs from the frozen baseline")
        _make_writable(destination)
        yield AttemptStorage(destination, actual)


def cold_manifest(directory: Path, *, byte_limit: int) -> bytes:
    """Fingerprint all files of a quiescent, exclusively owned native tree.

    The caller must hold exclusive access until the files are used. Reject
    links, special files, and concurrent changes under the cold-copy policy.
    """
    return _inventory(directory, byte_limit).payload


def seal_baseline(
    source: Path,
    destination: Path,
    *,
    byte_limit: int,
    timeout: float = 300,
) -> SealedBaseline:
    """Copy a trusted quiescent staging tree and pin its verified manifest.

    The native adapter establishes the consistency cut and stages all approved
    files before calling. Only this new artifact directory is changed or
    cleaned up. The returned digest identifies the filesystem part of the
    manifest. The caller binds the native state, configuration and scope
    evidence independently when registering the artifact.
    """
    original = _inventory(source, byte_limit)
    source = source.resolve(strict=True)
    _require_directory(destination.parent)
    destination = destination.parent.resolve(strict=True) / destination.name
    if destination.is_relative_to(source):
        raise ValueError("Baseline must be outside the staging tree")
    destination.mkdir(mode=0o700)
    try:
        state = destination / "state"
        state.mkdir(mode=0o700)
        _copy_tree(source, state, "copy", timeout)
        if (
            _inventory(source, byte_limit).payload != original.payload
            or _inventory(state, byte_limit).payload != original.payload
        ):
            raise ValueError("Cold state changed during baseline preparation")
        (destination / "manifest.json").write_bytes(original.payload)
        for root, _, files in destination.walk(top_down=False):
            for name in files:
                path = root / name
                path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
            root.chmod(stat.S_IMODE(root.stat().st_mode) & ~0o222)
        baseline = SealedBaseline(destination, _digest(original.payload))
        baseline.verify(byte_limit=byte_limit)
    except BaseException:
        _make_writable(destination)
        shutil.rmtree(destination)
        raise
    return baseline


@dataclass(frozen=True)
class _Inventory:
    payload: bytes
    sample: str


def _require_directory(path: Path, *, sealed: bool = False) -> os.stat_result:
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or (
        sealed and metadata.st_mode & 0o222
    ):
        raise ValueError("Expected an approved, non-link storage directory")
    return metadata


def _inventory(
    directory: Path, byte_limit: int, *, sealed: bool = False
) -> _Inventory:
    if byte_limit < 1:
        raise ValueError("A positive baseline byte budget is required")
    metadata = _require_directory(directory, sealed=sealed)
    directories: list[str] = []
    files: list[tuple[str, int, str]] = []
    admitted = 0
    for root, folders, names in directory.walk(on_error=_walk_error):
        for folder in folders:
            path = root / folder
            child = _require_directory(path, sealed=sealed)
            if child.st_dev != metadata.st_dev:
                raise ValueError("Nested filesystem in native state")
            directories.append(path.relative_to(directory).as_posix())
        for name in names:
            path = root / name
            before = path.lstat()
            if (
                not stat.S_ISREG(before.st_mode)
                or before.st_nlink != 1
                or before.st_dev != metadata.st_dev
                or (sealed and before.st_mode & 0o222)
            ):
                raise ValueError("Unexpected link or special native state file")
            admitted += before.st_size
            if admitted > byte_limit:
                raise ValueError("Baseline exceeds its byte budget")
            files.append(
                (
                    path.relative_to(directory).as_posix(),
                    before.st_size,
                    _verified_digest(path, before),
                )
            )
    if not files:
        raise ValueError("A baseline must contain native state files")
    files.sort()
    payload = json.dumps(
        {
            "format": 1,
            "directories": sorted(directories),
            "files": [
                {"path": path, "size": size, "sha256": digest}
                for path, size, digest in files
            ],
        },
        separators=(",", ":"),
    ).encode()
    sample = next((path for path, size, _ in files if size), files[0][0])
    return _Inventory(payload, sample)


def _walk_error(error: OSError) -> None:
    raise error


def _verified_digest(path: Path, expected: os.stat_result) -> str:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as file:
        before = os.fstat(file.fileno())
        if _file_state(before) != _file_state(expected):
            raise ValueError("Native state file changed before verification")
        checksum = hashlib.file_digest(file, "sha256").hexdigest()
        if _file_state(before) != _file_state(os.fstat(file.fileno())):
            raise ValueError("Native state file changed during verification")
    return checksum


def _file_state(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_nlink,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _clone_mode(
    source: Path, destination: Path, mode: CloneMode
) -> ActualCloneMode:
    if mode == "copy":
        return "copy"
    if mode not in {"auto", "reflink"}:
        raise ValueError("Unknown clone mode")
    with source.open("rb") as stable, TemporaryFile(dir=destination) as probe:
        original = stable.read(1)
        try:
            fcntl.ioctl(probe.fileno(), _FICLONE, stable.fileno())
        except OSError as error:
            if mode == "auto" and error.errno in _UNSUPPORTED:
                return "copy"
            raise
        if probe.read(1) != original:
            raise ValueError("Reflink verification returned unexpected bytes")
        probe.seek(0)
        probe.write(b"\x00" if original != b"\x00" else b"\x01")
        probe.flush()
        stable.seek(0)
        if stable.read(1) != original:
            raise ValueError("Reflink did not preserve the source bytes")
    return "reflink"


def _copy_tree(
    source: Path, destination: Path, mode: ActualCloneMode, timeout: float
) -> None:
    flag = "always" if mode == "reflink" else "never"
    subprocess.run(
        [
            _COPY,
            "-a",
            f"--reflink={flag}",
            "--",
            f"{source}/.",
            str(destination),
        ],
        check=True,
        timeout=timeout,
    )


def _make_writable(directory: Path) -> None:
    for root, _, files in directory.walk(on_error=_walk_error):
        root.chmod(stat.S_IMODE(root.stat().st_mode) | stat.S_IWUSR)
        for name in files:
            path = root / name
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                path.chmod(stat.S_IMODE(info.st_mode) | stat.S_IWUSR)

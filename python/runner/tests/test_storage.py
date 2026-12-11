"""Exercise sealed baseline and independent attempt storage."""

import errno
import fcntl
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

import pytest
from memscope_runner import storage

_LIMIT = 1024 * 1024


def _read(database: Path) -> list[tuple[str]]:
    with closing(
        sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    ) as db:
        return db.execute("SELECT content FROM memory").fetchall()


def _source(tmp_path: Path) -> Path:
    path = tmp_path / "source"
    path.mkdir()
    (path / "empty-dir").mkdir()
    with closing(sqlite3.connect(path / "history.sqlite")) as db:
        db.execute("CREATE TABLE memory (content TEXT)")
        db.execute("INSERT INTO memory VALUES ('original')")
        db.commit()
    return path


def test_sqlite_copies_do_not_change_the_baseline_or_other_arm(
    tmp_path: Path,
) -> None:
    """Keep two independent writes separate from native seed and baseline."""
    source = _source(tmp_path)
    baseline = storage.seal_baseline(
        source, tmp_path / "baseline", byte_limit=_LIMIT
    )
    with (
        baseline.clone(tmp_path, byte_limit=_LIMIT, mode="copy") as first,
        baseline.clone(tmp_path, byte_limit=_LIMIT) as second,
    ):
        assert first.mode == "copy"
        assert second.mode in {"copy", "reflink"}
        assert (second.directory / "empty-dir").is_dir()
        for attempt, expected in ((first, "control"), (second, "treatment")):
            with closing(
                sqlite3.connect(attempt.directory / "history.sqlite")
            ) as db:
                db.execute("UPDATE memory SET content = ?", (expected,))
                db.commit()
        assert _read(first.directory / "history.sqlite") == [("control",)]
        assert _read(second.directory / "history.sqlite") == [("treatment",)]
        assert _read(source / "history.sqlite") == [("original",)]
        assert _read(baseline.directory / "state/history.sqlite") == [
            ("original",)
        ]
    assert not list(tmp_path.glob("attempt-*"))
    baseline.verify(byte_limit=_LIMIT)


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "fifo"])
def test_unapproved_tree_entries_are_rejected(
    tmp_path: Path, kind: Literal["symlink", "hardlink", "fifo"]
) -> None:
    """Guard native artifact qualification against links and special files."""
    source = _source(tmp_path)
    destination = tmp_path / "baseline"
    target = source / "history.sqlite"
    extra = source / "extra"
    match kind:
        case "symlink":
            extra.symlink_to(target)
        case "hardlink":
            extra.hardlink_to(target)
        case "fifo":
            os.mkfifo(extra)
    with pytest.raises(ValueError, match="link or special"):
        storage.seal_baseline(source, destination, byte_limit=_LIMIT)
    assert not destination.exists()


def test_changed_file_or_manifest_refuses_an_attempt(tmp_path: Path) -> None:
    """Validate state and manifest pinned integrity before a clone."""
    baseline = storage.seal_baseline(
        _source(tmp_path), tmp_path / "baseline", byte_limit=_LIMIT
    )
    manifest = baseline.directory / "manifest.json"
    content = manifest.read_bytes()
    manifest.chmod(0o600)
    manifest.write_bytes(b" " + content[1:])
    manifest.chmod(0o400)
    with pytest.raises(ValueError, match="approved manifest"):
        with baseline.clone(tmp_path, byte_limit=_LIMIT):
            pytest.fail("The corrupt manifest was accepted")
    manifest.chmod(0o600)
    manifest.write_bytes(content)
    manifest.chmod(0o400)
    data = baseline.directory / "state/history.sqlite"
    data.chmod(0o600)
    data.write_bytes(b"changed")
    data.chmod(0o400)
    with pytest.raises(ValueError, match="manifest"):
        with baseline.clone(tmp_path, byte_limit=_LIMIT):
            pytest.fail("The corrupt file was accepted")
    assert not list(tmp_path.glob("attempt-*"))


def test_auto_fallback_is_specific_to_unsupported_clone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use ordinary copy only for an unsupported FICLONE request."""
    baseline = storage.seal_baseline(
        _source(tmp_path), tmp_path / "baseline", byte_limit=_LIMIT
    )

    def unsupported(*_args: int) -> int:
        raise OSError(errno.EXDEV, "different volume")

    monkeypatch.setattr(fcntl, "ioctl", unsupported)
    with baseline.clone(tmp_path, byte_limit=_LIMIT) as attempt:
        assert attempt.mode == "copy"
    with pytest.raises(OSError, match="different volume"):
        with baseline.clone(tmp_path, byte_limit=_LIMIT, mode="reflink"):
            pytest.fail("Strict cloning unexpectedly fell back")

    def permission_failure(*_args: int) -> int:
        raise OSError(errno.EPERM, "permission failure")

    monkeypatch.setattr(fcntl, "ioctl", permission_failure)
    with pytest.raises(OSError, match="permission failure"):
        with baseline.clone(tmp_path, byte_limit=_LIMIT):
            pytest.fail("A permission failure unexpectedly fell back")
    assert not list(tmp_path.glob("attempt-*"))


def test_attempt_and_baseline_budget_rejection_cleanup(tmp_path: Path) -> None:
    """Keep prior state and remove the attempt after execution fails."""
    source = _source(tmp_path)
    destination = tmp_path / "baseline"
    with pytest.raises(ValueError, match="byte budget"):
        storage.seal_baseline(source, destination, byte_limit=1)
    assert not destination.exists()
    baseline = storage.seal_baseline(source, destination, byte_limit=_LIMIT)
    with pytest.raises(RuntimeError, match="task failed"):
        with baseline.clone(tmp_path, byte_limit=_LIMIT, mode="copy"):
            raise RuntimeError("task failed")
    assert not list(tmp_path.glob("attempt-*"))
    baseline.verify(byte_limit=_LIMIT)


def test_post_attempt_source_change_is_reported(tmp_path: Path) -> None:
    """Detect baseline drift after using an otherwise valid clone."""
    baseline = storage.seal_baseline(
        _source(tmp_path), tmp_path / "baseline", byte_limit=_LIMIT
    )
    with pytest.raises(ValueError, match="manifest"):
        with baseline.clone(tmp_path, byte_limit=_LIMIT, mode="copy"):
            data = baseline.directory / "state/history.sqlite"
            data.chmod(0o600)
            data.write_bytes(b"changed during attempt")
            data.chmod(0o400)
    assert not list(tmp_path.glob("attempt-*"))

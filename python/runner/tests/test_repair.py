"""Check offline target exclusion and the exact independently claimed edit."""

import json
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest
from memscope_runner.repair import (
    ApprovedEdit,
    ApprovedRepair,
    RepairOwner,
    stopped_target,
)
from memscope_runner.storage import cold_manifest


def test_rejects_substituted_or_expired_native_preconditions() -> None:
    """Matching text alone cannot authorize a change to another native state."""
    target = uuid4()
    change = ApprovedRepair(
        target,
        "a" * 64,
        "b" * 64,
        "sha256:" + "c" * 64,
        "collection",
        (
            ApprovedEdit("record", "original", "replacement"),
            ApprovedEdit("related", "before", "after"),
        ),
        "d" * 64,
    )
    permit: dict[str, object] = {
        **asdict(change),
        "application_id": str(uuid4()),
        "target_id": str(target),
        "expires_at_seconds": int(time.time()) + 3600,
        "staged": True,
        "replacements": [asdict(edit) for edit in change.replacements],
    }
    digest = str(permit.pop("previous_points_sha256"))
    change.require_match(permit, digest)
    with pytest.raises(ValueError, match="differs"):
        change.require_match(
            {**permit, "replacements": [asdict(change.replacements[0])]}, digest
        )
    with pytest.raises(ValueError, match="differs"):
        change.require_match(
            {
                **permit,
                "replacements": [
                    asdict(edit) for edit in reversed(change.replacements)
                ],
            },
            digest,
        )
    for field in permit.keys() - {"expires_at_seconds", "application_id"}:
        with pytest.raises(ValueError, match="differs"):
            change.require_match({**permit, field: "substitution"}, digest)
    with pytest.raises(ValueError, match="differs"):
        change.require_match(permit, "e" * 64)
    for expiry in (None, False, 0, int(time.time()), "invalid"):
        with pytest.raises(ValueError, match="expired"):
            change.require_match(
                {**permit, "expires_at_seconds": expiry}, digest
            )


def test_exclusive_owner_and_immutable_target_cut(tmp_path: Path) -> None:
    """Reject concurrent use, aliases and a changed history at identical size."""
    root = tmp_path / "registered"
    root.mkdir(mode=0o700)
    history = root / "history.sqlite"
    history.write_bytes(b"before")
    with stopped_target(root) as identity:
        sealed = cold_manifest(root, byte_limit=64)
        with pytest.raises(BlockingIOError), stopped_target(root):
            pytest.fail("A second owner reached native dispatch")
    history.write_bytes(b"edited")
    with stopped_target(root) as reopened:
        assert identity == reopened
        assert cold_manifest(root, byte_limit=64) != sealed
    copy = tmp_path / "copied"
    copy.mkdir(mode=0o700)
    (copy / "history.sqlite").write_bytes(b"before")
    with stopped_target(copy) as duplicate:
        assert identity != duplicate
    alias = tmp_path / "alias"
    alias.symlink_to(root)
    with pytest.raises(OSError), stopped_target(alias):
        pytest.fail("Accepted an alias as the registered target")
    root.chmod(0o755)
    with pytest.raises(ValueError, match="owner-only"), stopped_target(root):
        pytest.fail("Accepted a shared directory")


def test_claim_requires_distinct_journal_and_never_retries(
    tmp_path: Path,
) -> None:
    """A missing claim response must not produce another authorization attempt."""
    binary = tmp_path / "owner"
    calls = tmp_path / "dispatch"
    binary.write_text(
        "#!/bin/sh\n"
        'test "$DATABASE_URL" = origin && test "$MEMSCOPE_RECHECK_DATABASE_URL" = fresh || exit 3\n'
        'test -z "$MEMSCOPE_READ_TOKEN" || exit 4\n'
        f'cat >> "{calls}"\n'
        "exit 1\n"
    )
    binary.chmod(0o700)
    with pytest.raises(ValueError, match="grant"):
        RepairOwner(binary, "origin", "fresh").call("approve", data={})
    payload: dict[str, object] = {
        "experiment": "experiment",
        "revision": "1",
        "target": "target",
    }
    for other in ("", "origin"):
        with pytest.raises(ValueError, match="fresh"):
            RepairOwner(binary, "origin", other).call("claim", data=payload)
    with pytest.raises(RuntimeError, match="claim"):
        RepairOwner(binary, "origin", "fresh").call("claim", data=payload)
    assert json.loads(calls.read_text()) == {
        "service": "repair",
        "request": {"method": "claim", "params": payload},
    }

"""Apply one claimed change on a stopped, owner-controlled instance."""

import fcntl
import json
import os
import stat
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import UUID


@dataclass(frozen=True)
class RepairOwner:
    """Use only the origin and fresh Journal credentials for repair commands."""

    binary: Path
    origin: str = field(repr=False)
    recheck: str = field(repr=False)

    def call(
        self,
        action: str,
        *,
        data: dict[str, object],
    ) -> dict[str, object]:
        """Submit a bounded request to Core without exposing owner credentials.

        A timeout after a claim or receipt requires owner reconciliation.
        This client never retries a native mutation.
        """
        if action not in (
            "claim",
            "authorize_promotion",
            "record",
            "prepare_recheck",
            "recheck",
        ):
            raise ValueError("The executor cannot grant repair authority")
        if not self.recheck or self.recheck == self.origin:
            raise ValueError("A fresh, independent Journal is required")
        environment = {
            "DATABASE_URL": self.origin,
            "MEMSCOPE_RECHECK_DATABASE_URL": self.recheck,
        }
        result = subprocess.run(
            [self.binary.resolve()],
            env=environment,
            input=json.dumps(
                {
                    "service": "repair",
                    "request": {"method": action, "params": data},
                }
            ),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if result.returncode:
            raise RuntimeError(
                f"Repair {action} failed: {result.stderr.strip()[-2048:]}"
            )
        response = json.loads(result.stdout)
        if not isinstance(response, dict):
            raise ValueError("Invalid response from the repair private worker")
        if action == "claim":
            identity = response.get("application_id")
            if not isinstance(identity, str) or not UUID(identity).int:
                raise ValueError("The repair permit needs an application ID")
        elif not isinstance(response.get("state"), str):
            raise ValueError("The owner did not acknowledge the operation")
        return response


@dataclass(frozen=True)
class ApprovedEdit:
    """One exact member of the frozen native change set."""

    native_id: str
    original_memory: str
    replacement_memory: str


@dataclass(frozen=True)
class ApprovedRepair:
    """Physical and logical preconditions independently pinned by the owner."""

    target_id: UUID
    baseline_sha256: str
    comparison_sha256: str
    image_sha256: str
    native_scope: str
    replacements: tuple[ApprovedEdit, ...]
    previous_points_sha256: str

    def require_match(
        self, grant: dict[str, object], before_points_sha256: str
    ) -> None:
        """Reject a substituted or expired change at the promotion boundary."""
        if (
            grant.get("target_id") != str(self.target_id)
            or grant.get("baseline_sha256") != self.baseline_sha256
            or grant.get("comparison_sha256") != self.comparison_sha256
            or grant.get("image_sha256") != self.image_sha256
            or grant.get("native_scope") != self.native_scope
            or grant.get("staged") is not True
            or grant.get("replacements")
            != [asdict(edit) for edit in self.replacements]
            or before_points_sha256 != self.previous_points_sha256
        ):
            raise ValueError(
                "The claimed change or complete native state differs"
            )
        expiry = grant.get("expires_at_seconds")
        if type(expiry) is not int or expiry <= time.time():
            raise ValueError("The repair approval has expired")


@contextmanager
def stopped_target(directory: Path) -> Iterator[str]:
    """Exclude all cooperating launchers of a dedicated offline target.

    The deployment must be owner-only and exclusively controlled by this
    launcher. The native adapter also enforces isolated backend access.
    Neither an advisory lock nor matching contents qualify a live instance.
    """
    descriptor = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        metadata = os.fstat(descriptor)
        if (
            metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o700
        ):
            raise ValueError("Expected a dedicated owner-only target directory")
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield f"{metadata.st_dev}:{metadata.st_ino}"
    finally:
        os.close(descriptor)

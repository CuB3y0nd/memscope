"""Read a locally approved native state comparison without exposing it to the Target."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from suite.snapshots.paired import PairedSnapshot
from suite.snapshots.replacement import Replacement

from benchmarks.inputs.json_fields import record, text


@dataclass(frozen=True)
class Comparison:
    """Freeze both arms to one baseline, original task, and independent reference."""

    baseline: PairedSnapshot
    replacement: Replacement
    digest: str

    @classmethod
    def read(
        cls, path: Path, workload_digest: str, reference_digest: str
    ) -> "Comparison":
        """Verify admitted input identities before opening the native restore."""
        content = path.read_bytes()
        data = record(json.loads(content))
        if (data["workload_sha256"], data["reference_sha256"]) != (
            workload_digest,
            reference_digest,
        ):
            raise ValueError(
                "The comparison does not approve this workload and reference"
            )
        baseline = Path(text(data["baseline"]))
        digest = text(data["baseline_sha256"])
        if not baseline.is_absolute() or not re.fullmatch(
            r"[a-f0-9]{64}", digest
        ):
            raise ValueError(
                "Expected an absolute baseline path and approved manifest digest"
            )
        edit = record(data["replacement"])
        return cls(
            PairedSnapshot(baseline, digest),
            Replacement(
                text(edit["native_id"]),
                text(edit["previous"]),
                text(edit["content"]),
            ),
            sha256(content).hexdigest(),
        )

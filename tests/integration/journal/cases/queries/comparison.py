"""Read a locally approved native state comparison without exposing it to the Target."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from httpx import Client
from model_preflight import inventory
from qdrant_client.models import Record
from replay.memory.store import Memory
from suite.snapshots.paired import PairedSnapshot, WorkloadBinding, capture_pair
from suite.snapshots.replacement import (
    Replacement,
    bodies,
    points_digest,
    replace_content,
)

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

    def prepare_arm(
        self,
        arm: Literal["control", "treatment"],
        store: Memory,
        binding: WorkloadBinding,
        before: dict[str, Record],
        bundle: Path,
        port: int,
        ollama: str,
    ) -> tuple[dict[str, Record], dict[str, object]]:
        """Verify the frozen precondition and seal the actual state before dispatch."""
        self.replacement.expected_after(bodies(before))
        after = (
            replace_content(store, binding.scope, before, self.replacement)
            if arm == "treatment"
            else before
        )
        capture_pair(store, bundle, binding, port, ollama_url=ollama)
        return after, {
            "arm": arm,
            "plan_sha256": self.digest,
            "baseline_sha256": self.baseline.sha256,
            "previous_points_sha256": points_digest(before),
            "task_entry_points_sha256": points_digest(after),
            "changed_records": int(arm == "treatment"),
        }

    def mutation_reference(
        self,
        events: list[object],
        arm: Literal["control", "treatment"],
        source: str,
    ) -> str | None:
        """Identify the captured edit without treating delivery order as execution order."""
        observations = [
            (event, record(event["observation"]))
            for event in map(record, events)
        ]
        mutations = [
            (event, observation)
            for event, observation in observations
            if record(observation["payload"])["kind"] == "mutation"
        ]
        if arm == "control" and not mutations:
            return None
        if arm != "treatment" or len(mutations) != 1:
            raise ValueError(
                "Unexpected mutation coverage in the comparison arm"
            )
        ((event, observed),) = mutations
        payload = record(observed["payload"])
        if (
            event["source_id"] != source
            or payload["native_id"] != self.replacement.native_id
            or payload["text"] != self.replacement.content
            or payload["change"] != "write"
            or not observed.get("operation_id")
            or observed.get("run_id") is not None
        ):
            raise ValueError(
                "The captured mutation does not match the approved standalone update"
            )
        return text(observed["event_id"])


def verify_models(ollama: str, scratch: Path) -> dict[str, object]:
    """Verify the installed Ollama model digests before opening the frozen state."""
    paths = {key: scratch / f"ollama-{key}.json" for key in ("tags", "version")}
    with Client(base_url=ollama, timeout=5, trust_env=False) as client:
        for endpoint, path in paths.items():
            response = client.get(f"/api/{endpoint}")
            response.raise_for_status()
            path.write_bytes(response.content)
    return inventory(paths["tags"], paths["version"])

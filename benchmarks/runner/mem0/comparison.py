"""Read a locally approved native state comparison without exposing it to the Target."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from benchmark_agent.memory.store import Memory
from memscope_runner.fields import items, record, text
from qdrant_client.models import Record

from benchmarks.runner.mem0.paired import (
    PairedSnapshot,
    WorkloadBinding,
    capture_pair,
)
from benchmarks.runner.mem0.replacement import (
    Replacement,
    bodies,
    points_digest,
    replace_on_copy,
)


@dataclass(frozen=True)
class Comparison:
    """Freeze both arms to one baseline, original task, and independent reference."""

    baseline: PairedSnapshot
    replacements: tuple[Replacement, ...]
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
        return cls(
            PairedSnapshot(baseline, digest),
            replacement_set(data["replacements"]),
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
        base_url: str,
    ) -> tuple[dict[str, Record], dict[str, object]]:
        """Verify the frozen precondition and seal the actual state before dispatch."""
        if arm == "treatment":
            after = replace_on_copy(
                store, binding.scope, before, self.replacements
            )
        else:
            values = bodies(before)
            for edit in self.replacements:
                edit.expected_after(values)
            after = before
        capture_pair(
            store,
            bundle,
            binding,
            port,
            base_url=base_url,
            session_db=self.baseline.session(),
        )
        return after, {
            "arm": arm,
            "plan_sha256": self.digest,
            "baseline_sha256": self.baseline.sha256,
            "previous_points_sha256": points_digest(before),
            "task_entry_points_sha256": points_digest(after),
            "changed_records": len(self.replacements)
            if arm == "treatment"
            else 0,
        }

    def mutation_references(
        self,
        events: list[object],
        arm: Literal["control", "treatment"],
        source: str,
    ) -> list[dict[str, str]]:
        """Bind each actual standalone write to its immutable edit position."""
        expected = {
            entry.native_id: entry.content for entry in self.replacements
        }
        mutations: dict[str, str] = {}
        operations: set[str] = set()
        for event in map(record, events):
            observation = record(event["observation"])
            payload = record(observation["payload"])
            if payload["kind"] != "mutation":
                continue
            native_id = text(payload["native_id"])
            operation = observation.get("operation_id")
            if (
                arm != "treatment"
                or event["source_id"] != source
                or native_id not in expected
                or native_id in mutations
                or payload.get("text") != expected[native_id]
                or payload["change"] != "write"
                or not isinstance(operation, str)
                or not operation
                or operation in operations
                or observation.get("run_id") is not None
            ):
                raise ValueError(
                    "The captured mutations differ from the approved set"
                )
            mutations[native_id] = text(observation["event_id"])
            operations.add(operation)
        if arm == "control":
            return []
        if mutations.keys() != expected.keys() or len(
            set(mutations.values())
        ) != len(mutations):
            raise ValueError("The capture does not cover the complete edit set")
        return [
            {"source_id": source, "event_id": mutations[edit.native_id]}
            for edit in self.replacements
        ]


def replacement_set(raw: object) -> tuple[Replacement, ...]:
    """Parse the ordered exact replacements frozen by the owner."""
    result = tuple(
        Replacement(
            text(edit["native_id"]),
            text(edit["previous"]),
            text(edit["content"]),
        )
        for edit in map(record, items(raw))
    )
    if not 1 <= len(result) <= 4 or len(
        {edit.native_id for edit in result}
    ) != len(result):
        raise ValueError(
            "A candidate requires one to four distinct replacement records"
        )
    return result

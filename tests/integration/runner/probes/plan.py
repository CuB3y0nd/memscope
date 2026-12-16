"""Bind one prospective behavior experiment to an observed native change."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from backends.mem0.suite.snapshots.paired import PairedSnapshot
from backends.mem0.suite.snapshots.replacement import Replacement
from cases.queries.comparison import Comparison

from benchmarks.evaluators.behavior.probes import admit_questions
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.prepared import read_prepared


def read(path: Path) -> dict[str, object]:
    """Read one owner-side object. A missing or malformed file stops dispatch."""
    return record(json.loads(path.read_bytes()))


def digest(path: Path) -> str:
    """Pin a retained observation or plan independently of its file location."""
    return sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class ProbePlan:
    """Only the questions and the restored state can enter either Target.

    The reference is the original history, never a published answer or a
    value taken from the correction. Freeze the rubric before observing any
    downstream behavior.
    """

    comparison: Comparison
    inventory: dict[str, object]
    tasks: dict[str, str]
    workload: Path
    rubric: str

    @classmethod
    def load(cls, path: Path) -> "ProbePlan":
        """Check the actual baseline, independent review and original history."""
        return cls._parse(path.read_bytes())

    @classmethod
    def _parse(cls, raw: bytes) -> "ProbePlan":
        """Validate the exact approved data before its publication and use."""
        plan = record(json.loads(raw))
        origin = Path(text(plan["origin"]))
        workload = Path(text(plan["workload"]))
        if not origin.is_absolute() or not workload.is_absolute():
            raise ValueError("Expected absolute owner paths")
        inventory = record(plan["inventory"])
        if (
            inventory != read(origin / "inventory.json")
            or digest(workload) != inventory["workload_sha256"]
            or digest(origin / "journal.json") != plan["journal_sha256"]
        ):
            raise ValueError("The admitted source or native state has changed")
        original, task = read_prepared(workload)
        baseline = PairedSnapshot(
            origin / "native", text(inventory["baseline_sha256"])
        )
        manifest = baseline.verified_manifest()
        binding = manifest["workload"]
        if (
            task is not None
            or binding.history_sha256 != inventory["workload_sha256"]
            or binding.scope != original.history_id
            or binding.session_ids
            != tuple(s.session_id for s in original.sessions)
            or binding.ingestion_policy != "original_history_prefix"
            or binding.embedding_source != "llama.cpp"
            or manifest.get("entity_index") is not None
        ):
            raise ValueError("A paired, ingestion-only prefix is required")
        draft = record(plan["draft"])
        review = record(record(plan["review"])["review"]).copy()
        text(review.pop("basis"))
        first, second, normal = admit_questions(record(draft["tasks"]), review)
        edit = record(plan["replacement"])
        replacement = Replacement(
            text(edit["native_id"]),
            text(edit["previous"]),
            text(edit["content"]),
        )
        records = {k: text(v) for k, v in record(inventory["records"]).items()}
        replacement.expected_after(records)
        observed, _, _ = write_evidence(
            origin / "journal.json", replacement.native_id, replacement.previous
        )
        if any(plan[key] != value for key, value in observed.items()):
            raise ValueError(
                "The approved write or its extraction source changed"
            )
        rubric = text(plan["rubric"])
        if not rubric.strip():
            raise ValueError("Missing prospective behavior criterion")
        return cls(
            Comparison(baseline, replacement, sha256(raw).hexdigest()),
            inventory,
            {"original": first, "variant": second, "normal": normal},
            workload,
            rubric,
        )


def write_evidence(
    journal: Path, native_id: str, previous: str
) -> tuple[dict[str, object], str, str]:
    """Join one immutable version to the extraction within its operation.

    Return the write, version and extraction references, the actual session
    identity, and the recorded provider request. Reject ambiguous writes,
    changed values, incomplete requests and inconsistent source identities.
    """
    events = list(map(record, items(read(journal)["events"])))
    writes = []
    for entry in events:
        payload = record(record(entry["observation"])["payload"])
        if payload["kind"] == "mutation" and payload["native_id"] == native_id:
            writes.append(entry)
    if len(writes) != 1:
        raise ValueError("Expected one observed native write")
    payload = record(record(writes[0]["observation"])["payload"])
    if payload["text"] != previous:
        raise ValueError("Observed body differs from the quiescent inventory")
    source = text(payload["extraction_event_id"])
    (extraction,) = [
        entry
        for entry in events
        if entry["source_id"] == writes[0]["source_id"]
        and record(entry["observation"])["event_id"] == source
    ]
    return bind_extraction(writes[0], extraction)


def bind_extraction(
    mutation: dict[str, object], extraction: dict[str, object]
) -> tuple[dict[str, object], str, str]:
    """Bind one actual version to its original returned model operation.

    A caller comparing an entire native inventory additionally checks the
    selected body. A streaming reader uses the immutable event directly.
    Both require the same registered source, producer and operation scope.
    """
    write = record(mutation["observation"])
    payload = record(write["payload"])
    source = text(payload["extraction_event_id"])
    request = record(record(extraction["content_evidence"])["model_request"])
    operation = record(extraction["observation"])
    if (
        payload["kind"] != "mutation"
        or payload["change"] != "write"
        or mutation["source_id"] != extraction["source_id"]
        or operation["event_id"] != source
        or not write.get("operation_id")
        or any(
            write[key] != operation[key]
            for key in (
                "operation_id",
                "session_id",
                "producer_id",
                "producer_epoch",
            )
        )
        or record(operation["payload"]).get("name") != "extract"
        or record(operation["payload"]).get("status") != "returned"
        or request["status"] != "available"
        or not text(request["text"])
        or not mutation["observed_version_id"]
    ):
        raise ValueError("Incomplete source binding for the native record")
    references: dict[str, object] = {
        "write_event": text(write["event_id"]),
        "extraction_event": source,
        "version": text(mutation["observed_version_id"]),
    }
    return references, text(operation["session_id"]), text(request["text"])


def freeze(
    directory: Path,
    workload: Path,
    native_id: str,
    content: str,
    rubric: str,
) -> Path:
    """Freeze evidence, neutral questions, edit and expectations before replay.

    Restrict the trial to an actual, individually observed write with a retained
    extraction request. More complex histories require separate lineage review.
    """
    origin = directory / "origin"
    inventory = read(origin / "inventory.json")
    previous = text(record(inventory["records"])[native_id])
    journal = origin / "journal.json"
    approved = read(directory / "probes" / "review.json")
    output = directory / "plan.json"
    references, _, _ = write_evidence(journal, native_id, previous)
    candidate = {
        "origin": str(origin.resolve()),
        "workload": str(workload.resolve()),
        "inventory": inventory,
        "journal_sha256": digest(journal),
        **references,
        "replacement": {
            "native_id": native_id,
            "previous": previous,
            "content": content,
        },
        "draft": approved["draft"],
        "review": approved["review"],
        "rubric": rubric,
    }
    ProbePlan._parse(json.dumps(candidate).encode())
    save_private(output, candidate)
    return output

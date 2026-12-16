"""Recheck a retained application trace before sharing any excerpts."""

import json
from pathlib import Path

from benchmarks.inputs.json_fields import integer, items, record, text
from runner.experiments.attempt import TaskAttempt
from runner.experiments.checkpoint_evidence import verify_checkpoint
from runner.experiments.cold_copy import _COLLECTION
from runner.probes.compare import request_without_memory
from runner.probes.plan import digest
from runner.restored.checkpoint import CHECKPOINT_FILE


def verify_entry(directory: Path, attempt: TaskAttempt) -> dict[str, str]:
    """Reject a different restored copy, including a metadata-only change."""
    if (
        digest(directory / "checkpoint-manifest.json")
        != attempt.artifact.sha256
    ):
        raise ValueError("Different task-entry manifest")
    path = directory / CHECKPOINT_FILE
    manifest = attempt.artifact.verified_manifest()
    return verify_checkpoint(
        path.read_bytes(),
        path,
        _COLLECTION,
        manifest["workload"].scope,
        attempt.records,
        attempt.points_sha256,
    ).values


def _body(value: object) -> dict[str, object]:
    """Reject missing parts before decoding the observed provider body."""
    body = record(value)
    if body["status"] != "available":
        raise ValueError("Missing model or task evidence")
    return record(json.loads(text(body["text"])))


def submitted_memory(
    context: dict[str, object], question: str, answer: str
) -> tuple[dict[str, object], dict[str, object]]:
    """Confirm the one literal insertion from this application profile.

    Compare the question and answer at both the application and model
    boundaries. Keep the rest of the request private for arm comparison.
    """
    request = _body(context["request"])
    response = _body(context["response"])
    messages = items(request["messages"])
    if (
        len(messages) < 2
        or messages[-1] != {"role": "user", "content": question}
        or response["content"] != answer
    ):
        raise ValueError("Model exchange differs from the recorded task")
    (fragment,) = map(record, items(context["memories"]))
    (source,) = map(record, items(fragment["sources"]))
    position = integer(source["position"])
    memory = text(record(fragment["injected"])["text"])
    return {"position": position, "text": memory}, request_without_memory(
        request, memory
    )


def verified_input(
    journal: dict[str, object],
    trace: dict[str, object],
    records: dict[str, str],
) -> tuple[dict[str, object], dict[str, object]]:
    """Match a resolved Run to the raw events retained for that same source."""
    events = list(map(record, items(journal["events"])))
    execution = text(trace["source_id"])

    def payload(
        entry: dict[str, object], source: str, kind: str
    ) -> dict[str, object]:
        (observed,) = [
            record(event["observation"])
            for event in events
            if event["source_id"] == source
            and record(event["observation"])["event_id"] == entry["event_id"]
        ]
        data = record(observed["payload"])
        if (
            data["kind"] != kind
            or observed.get("run_id") != trace["run_id"]
            or observed["session_id"] != trace["session_id"]
        ):
            raise ValueError("Observation belongs to another task")
        return data

    start = payload(record(trace["start"]), execution, "task_started")
    (search,) = map(record, items(record(trace["recalls"])["searches"]))
    recall = payload(search, text(search["source_id"]), "retrieval")
    question = text(search["query"])
    if (
        _body(start["input"])["question"] != question
        or recall["query"] != question
    ):
        raise ValueError("Question differs across application and backend")
    hits = list(map(record, items(search["hits"])))
    for hit, raw in zip(hits, map(record, items(recall["hits"])), strict=True):
        identity = text(hit["native_id"])
        if (
            identity != raw["native_id"]
            or hit["text"] != raw["text"]
            or records[identity] != hit["text"]
        ):
            raise ValueError("Hit does not match the native readback")
    (context,) = map(record, items(trace["contexts"]))
    actual = payload(context, execution, "context_use")
    if any(
        actual[key] != context[key]
        for key in (
            "request",
            "response",
            "invocation_id",
            "model",
            "mapping_coverage",
        )
    ):
        raise ValueError("Recorded provider evidence differs from the event")
    result = record(trace["result"])
    completed = payload(result, execution, "task_result")
    if (
        completed["outcome"] != "completed"
        or completed["output"] != result["output"]
    ):
        raise ValueError("Recorded answer differs from the event")
    memory, prompt = submitted_memory(context, question, text(result["output"]))
    position = integer(memory["position"])
    (raw_memory,) = map(record, items(actual["memories"]))
    if raw_memory["sources"] != [
        {
            "source_id": search["source_id"],
            "event_id": search["event_id"],
            "position": position,
            "native_id": hits[position]["native_id"],
        }
    ] or raw_memory["injected"] != {
        "status": "available",
        "text": memory["text"],
    }:
        raise ValueError("Submitted memory differs from the observed input")
    return memory, prompt

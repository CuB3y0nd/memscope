"""Qualify a recorded independent task at its sealed pre-task state."""

import json
from dataclasses import asdict
from pathlib import Path
from urllib.parse import quote, urlencode

from benchmark_agent.memory.context import pack
from journal_evidence import ReadResource, read_content
from memscope_runner.fields import items, record, text
from memscope_runner.worker import save_private

from benchmarks.runner.restored.verification import qualified_task


def _body(
    get: ReadResource, source: str, event: str, payload: object, field: str
) -> str:
    """Read complete inline or attached text from the same authorized event."""
    value = record(payload)
    if value["status"] == "available":
        return text(value["text"])
    content = get(f"events/{quote(source, safe='')}/{quote(event, safe='')}")
    (summary,) = [
        entry
        for entry in map(record, items(content.get("contents", [])))
        if entry["field"] == field
    ]
    resolved = read_content(get, source, event, summary)
    if resolved["status"] != "available":
        raise ValueError(f"The original {field} was not captured in full")
    return resolved["text"]


def retain_original_task(
    get: ReadResource,
    source: str,
    backend: str,
    frame: dict[str, object],
    journal: dict[str, object],
    checkpoint: str,
    path: Path,
) -> dict[str, object]:
    """Bind one actual start, terminal result and tool-free request to its checkpoint.

    The source launcher passes the only task sent after sealing the prefix.
    The Journal supplies the immutable input, verified business date, exact
    recall slots and actual provider request. Keep the packet on the owner side.
    """
    task = qualified_task(frame)
    rows = list(map(record, items(journal["events"])))
    (entry,) = [
        row
        for row in rows
        if row["source_id"] == source
        and record(record(row["observation"])["payload"])["kind"]
        == "task_started"
    ]
    observed = record(entry["observation"])
    through = text(journal["through"])
    run_id = text(observed["run_id"])
    run = get(
        f"runs/{quote(source, safe='')}/{quote(run_id, safe='')}?"
        + urlencode({"through": through})
    )
    start, result = record(run["start"]), record(run["result"])
    provided = record(start["input"])
    event = text(observed["event_id"])
    business_date = (
        task.reference_date.isoformat()
        if task.reference_date is not None
        else None
    )
    if (
        record(run["coverage"])["through"] != through
        or start["event_id"] != event
        or observed["session_id"] != task.session_id
        or provided["status"] != "available"
        or json.loads(text(provided["text"])) != frame
        or result["outcome"] != "completed"
        or run["tools"]
        or run.get("tools_truncated")
        or run.get("contexts_truncated")
        or record(start.get("business_time") or {}).get("date") != business_date
    ):
        raise ValueError(
            "The original task has incomplete or incompatible evidence"
        )
    (context,) = map(record, items(run["contexts"]))
    recalls = record(run["recalls"])
    (recall,) = map(record, items(recalls["searches"]))
    if (
        context["mapping_coverage"] != "complete"
        or recalls["truncated"]
        or recall["source_id"] != backend
        or recall["query"] != task.question
    ):
        raise ValueError(
            "The original model request lacks a verified native recall"
        )
    hits = list(map(record, items(recall["hits"])))
    injected, placements = pack(
        {
            "results": [
                {"id": item["native_id"], "memory": item["text"]}
                for item in hits
            ]
        },
        task.recall,
    )
    for placed, fragment in zip(
        placements, map(record, items(context["memories"])), strict=True
    ):
        (origin,) = map(record, items(fragment["sources"]))
        if (
            origin["source_id"] != backend
            or origin["event_id"] != recall["event_id"]
            or origin["position"] != placed.position
            or fragment["injected"]
            != {"status": "available", "text": placed.text}
        ):
            raise ValueError(
                "The original memory fragment lacks a verified recall slot"
            )
    context_event = text(context["event_id"])
    model = record(
        json.loads(
            _body(
                get, source, context_event, context["request"], "model_request"
            )
        )
    )
    messages = items(model["messages"])
    if (
        not placements
        or len(messages) != 3
        or record(messages[0])["role"] != "system"
        or messages[1:]
        != [
            {"role": "user", "content": injected},
            {"role": "user", "content": task.model_question},
        ]
    ):
        raise ValueError(
            "The original request did not submit recall and the approved question"
        )
    save_private(
        path,
        {
            "checkpoint_sha256": checkpoint,
            "start": {"source_id": source, "event_id": event},
            "run_id": run_id,
            "through": through,
            "frame": frame,
            "recall_policy": asdict(task.recall),
            "model_request": model,
            "records": [
                {"native_id": placed.identity, "text": placed.text}
                for placed in placements
            ],
        },
    )
    return entry

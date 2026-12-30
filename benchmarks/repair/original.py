"""Qualify an observed task and its captured dependencies at its native cut."""

import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, urlencode

from benchmark_agent.memory.context import RecordedRecall, pack_recorded
from benchmark_agent.memory.observation_time import extraction_day
from benchmark_agent.profile import PROFILE
from benchmark_agent.protocol import TaskRequest, parse_request, read_request_id
from memscope_runner.fields import items, record, text
from memscope_runner.worker import save_private

from benchmarks.runner.evidence import JournalExport, ReadResource, read_content
from benchmarks.runner.model_recording import Playback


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
    journal: JournalExport,
    checkpoint: str,
    path: Path,
    dependencies: dict[str, object],
) -> dict[str, object]:
    """Bind one actual start, terminal result and ordered effects to its checkpoint.

    The owner has sealed the prefix before dispatch and retains every model
    exchange through the response boundary. Journal proof binds that tape
    and any tool replies to the ordinary task and its actual effects.
    """
    task = parse_request(frame, read_request_id(frame))
    if not isinstance(task, TaskRequest):
        raise ValueError("Expected an observed application task")
    rows = journal["events"]
    (entry,) = [
        row
        for row in rows
        if row["source_id"] == source
        and record(record(row["observation"])["payload"])["kind"]
        == "task_started"
        and _matches_frame(row, frame)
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
        or run.get("tools_truncated")
        or run.get("contexts_truncated")
        or record(start.get("business_time") or {}).get("date") != business_date
    ):
        raise ValueError(
            "The original task has incomplete or incompatible evidence"
        )
    contexts = list(map(record, items(run["contexts"])))
    if not contexts:
        raise ValueError("The original task has no observed model invocation")
    recall = recorded_recall(run, backend, task.question)
    injected, _, filtered = pack_recorded(
        {
            "results": [
                {"id": item["native_id"], "memory": item["text"]}
                for item in recall.hits
            ]
        },
        task.recall,
        recall.slots,
        requires_recall=task.requires_recall,
    )
    if filtered and contexts[0]["mapping_coverage"] != "complete":
        raise ValueError("The filtered request has incomplete recall mappings")
    observed_models = recorded_model_requests(get, source, run)
    tape = Playback.parse(dependencies["models"])
    native_days = {
        day
        for call in tape.calls
        if call.request["model"] == PROFILE["extraction"]["name"]
        for message in map(record, items(call.request["messages"]))
        if message.get("role") == "user"
        and isinstance(content := message.get("content"), str)
        and (day := extraction_day(content)) is not None
    }
    if len(native_days) > 1:
        raise ValueError(
            "The native extraction clock changed during the original task"
        )
    if observed_models != [
        call.request
        for call in tape.calls
        if call.request["model"] == PROFILE["answer"]["name"]
    ]:
        raise ValueError(
            "The model tape did not match the Journal's actual invocations"
        )
    model = observed_models[0]
    messages = items(model["messages"])
    if (
        len(messages) < 2
        or record(messages[0])["role"] != "system"
        or (injected and messages[1] != {"role": "user", "content": injected})
        or messages[-1] != {"role": "user", "content": task.model_question}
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
            "model_requests": observed_models,
            "recall": asdict(recall),
            "tools": recorded_tools(get, source, run),
            "dependencies_sha256": sha256(
                (path.parent / "dependencies.json").read_bytes()
            ).hexdigest(),
            "answer": result["output"],
            "native_day": next(iter(native_days), None),
            "mutations": mutations_for_run(rows, run_id, backend),
            "requires_dependency_replay": (
                task.remember_input
                or filtered
                or len(messages) != (3 if injected else 2)
                or bool(dependencies["tool_enabled"])
                or len(observed_models) != 1
            ),
        },
    )
    return entry


def _matches_frame(row: dict[str, object], frame: dict[str, object]) -> bool:
    """Match a full application frame among other recorded task inputs."""
    value = record(record(record(row["observation"])["payload"])["input"])
    if value["status"] != "available":
        return False
    try:
        candidate: object = json.loads(text(value["text"]))
    except json.JSONDecodeError:
        return False
    return candidate == frame


def recorded_tools(
    get: ReadResource, source: str, run: dict[str, object]
) -> list[dict[str, str]]:
    """Expose complete returned Bash data from the same authorized task only."""
    tools = []
    for tool in map(record, items(run["tools"])):
        arguments = record(tool["arguments"])
        if (
            tool["tool_name"] != "bash"
            or tool["status"] != "returned"
            or arguments["status"] != "available"
        ):
            raise ValueError(
                "The original tool result is unsupported or incomplete"
            )
        values = record(json.loads(text(arguments["text"])))
        if values.keys() != {"command"}:
            raise ValueError("Unexpected recorded tool arguments")
        tools.append(
            {
                "command": text(values["command"]),
                "output": _body(
                    get,
                    source,
                    text(tool["event_id"]),
                    tool["output"],
                    "tool_output",
                ),
            }
        )
    return tools


def recorded_model_requests(
    get: ReadResource, source: str, run: dict[str, object]
) -> list[dict[str, object]]:
    """Read the complete ordered requests owned by this actual task."""
    if run["contexts_truncated"]:
        raise ValueError("The recorded model request sequence is incomplete")
    return [
        record(
            json.loads(
                _body(
                    get,
                    source,
                    text(item["event_id"]),
                    item["request"],
                    "model_request",
                )
            )
        )
        for item in map(record, items(run["contexts"]))
    ]


def recorded_recall(
    run: dict[str, object], backend: str, question: str
) -> RecordedRecall:
    """Bind actual submitted fragments to their ordered native recall slots."""
    recalled = record(run["recalls"])
    (search,) = map(record, items(recalled["searches"]))
    if (
        recalled["truncated"]
        or search["source_id"] != backend
        or search["query"] != question
    ):
        raise ValueError(
            "The original recall sequence is incomplete or unrelated"
        )
    hits = [
        {"native_id": text(hit["native_id"]), "text": text(hit["text"])}
        for hit in map(record, items(search["hits"]))
    ]
    context = record(items(run["contexts"])[0])
    slots: list[int] = []
    for fragment in map(record, items(context["memories"])):
        (origin,) = map(record, items(fragment["sources"]))
        slot = origin["position"]
        if (
            type(slot) is not int
            or not 0 <= slot < len(hits)
            or origin["source_id"] != backend
            or origin["event_id"] != search["event_id"]
            or fragment["injected"]
            != {"status": "available", "text": hits[slot]["text"]}
        ):
            raise ValueError(
                "The original memory fragment lacks a verified recall slot"
            )
        slots.append(slot)
    return RecordedRecall(hits, slots)


def mutations_for_run(
    rows: list[dict[str, object]], run_id: str, backend: str
) -> list[dict[str, object]]:
    """Keep the ordered committed operations independently of attempt IDs."""
    effects: list[dict[str, object]] = []
    for row in sorted(rows, key=lambda item: int(text(item["position"]))):
        observation = record(row["observation"])
        payload = record(observation["payload"])
        if (
            row["source_id"] == backend
            and observation.get("run_id") == run_id
            and payload["kind"] == "mutation"
        ):
            effects.append(
                {
                    key: payload[key]
                    for key in ("change", "text")
                    if key in payload
                }
            )
    return effects

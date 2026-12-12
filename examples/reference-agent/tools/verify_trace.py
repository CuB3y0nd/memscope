"""Verify a replay trace against the recall and the original Journal write."""

import argparse
import getpass
import json
import os
from pathlib import Path
from typing import Any

from journal_evidence import (
    ReadResource,
    journal_reader,
    read_content,
    save_journal,
)


def main() -> None:
    """Resolve the exact references and compare the actual outgoing fragment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--port", type=int, default=5700)
    parser.add_argument(
        "--journal-output",
        type=Path,
        help="Save the replay's Journal evidence to a new file.",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    trace = json.loads(args.trace.read_text(encoding="utf-8"))
    reader: ReadResource | None = None

    def get(path: str) -> dict[str, Any]:
        nonlocal reader
        if reader is None:
            token = os.environ.get("MEMSCOPE_READ_TOKEN") or getpass.getpass(
                "Workbench read token: "
            )
            reader = journal_reader(args.port, token)
        return reader(path)

    backend = trace["backend_source_id"]
    execution = trace["execution_source_id"]
    if backend == execution:
        raise SystemExit(
            "The replay requires separate backend and execution sources."
        )
    run_path = f"runs/{execution}/{trace['run_id']}"
    run = None
    if args.journal_output is not None:
        try:
            run = save_journal(
                get, backend, execution, trace["run_id"], args.journal_output
            )
        except FileExistsError:
            raise SystemExit(
                "The Journal output file already exists. Choose a new path."
            ) from None
        if run is None:
            raise SystemExit(
                "The Journal has no context or result for the replay. Review the saved evidence."
            )

    if not trace["journal_delivery_confirmed"]:
        raise SystemExit("Journal delivery was incomplete.")
    context = trace["context_use"]
    if context is None:
        raise SystemExit("The model request did not verify the fragment.")
    retrieval_id = trace["retrieval_event_id"]
    if retrieval_id is None:
        raise SystemExit("The recall event was not queued.")
    recall = get(f"events/{backend}/{retrieval_id}")
    position = context["recall_position"]
    version_id = recall["recall_versions"][position]
    if version_id is None:
        raise SystemExit("The Journal could not verify the recalled version.")
    version = get(f"memory-versions/{version_id}")
    write = get(f"events/{backend}/{version['captured_by']}")
    if run is None:
        run = get(run_path)
    hit = recall["observation"]["payload"]["hits"][position]

    if (
        recall["observation"]["session_id"] != trace["session_id"]
        or run["session_id"] != trace["session_id"]
        or run["run_id"] != trace["run_id"]
        or recall["observation"].get("run_id") != run["run_id"]
    ):
        raise SystemExit(
            "The recall and model result do not share the replay task and session."
        )
    if write["observation"]["session_id"] == trace["session_id"]:
        raise SystemExit(
            "The recall and original write must come from separate sessions."
        )
    if (
        version["version_id"] != version_id
        or write["observed_version_id"] != version_id
        or write["observation"]["event_id"] == version_id
        or hit["mutation_event_id"] != write["observation"]["event_id"]
    ):
        raise SystemExit(
            "The recalled version does not resolve to its original write."
        )
    requests = trace["model_requests"]
    context_event_id = requests[0].get("context_event_id") if requests else None
    recorded_context = next(
        (
            observation
            for observation in run["contexts"]
            if observation["event_id"] == context_event_id
        ),
        None,
    )
    if recorded_context is None:
        raise SystemExit(
            "The initial model request has no matching Journal event."
        )
    origin = {
        "source_id": backend,
        "event_id": retrieval_id,
        "position": position,
        "version_id": version_id,
    }
    fragments = [
        memory["injected"]
        for memory in recorded_context["memories"]
        for source in memory["sources"]
        if source is not None
        and all(source.get(key) == value for key, value in origin.items())
    ]
    if (
        len(fragments) != 1
        or fragments[0]["status"] != "available"
        or recall["source_id"] != backend
        or write["source_id"] != backend
        or run["source_id"] != execution
    ):
        raise SystemExit(
            "The Journal could not verify the recorded recall slot in context."
        )
    if not (hit["native_id"] == context["native_id"] == version["native_id"]):
        raise SystemExit(
            "The native memory identity differs across the recorded evidence."
        )
    if not (
        hit["text"]
        == context["text"]
        == fragments[0]["text"]
        == version["text"]
        == write["observation"]["payload"]["text"]
    ):
        raise SystemExit(
            "The outgoing fragment differs from the recorded memory text."
        )
    if (
        run["result"] is None
        or run["result"]["outcome"] != "completed"
        or run["result"]["output"] != trace["output"]
    ):
        raise SystemExit("The Journal could not verify the recorded answer.")
    print(
        f"Verified recall position {position} against its original write and model context."
    )
    if run["tools"] or any(request["tool_results"] for request in requests):
        _verify_tool_results(get, execution, run, requests)
    print(json.dumps(trace["output"]))


def _verify_tool_results(
    get: ReadResource,
    execution: str,
    run: dict[str, Any],
    requests: list[dict[str, Any]],
) -> None:
    """Verify tool names and text in both native and submitted evidence."""
    expected = requests[-1]["tool_results"] if requests else []
    if run["tools_truncated"] or len(run["tools"]) != len(expected):
        raise SystemExit("Tool results differ from the recorded operations.")
    for operation, result in zip(run["tools"], expected, strict=True):
        if (
            operation["tool_name"] != result["name"]
            or operation["status"] != "returned"
            or _observed_text(
                get, execution, operation, "output", "tool_output"
            )
            != result["content"]
        ):
            raise SystemExit(
                "Tool results differ from the recorded operations."
            )
    contexts_by_id = {
        context["event_id"]: context for context in run["contexts"]
    }
    for submission in requests:
        event_id = submission["context_event_id"]
        context = contexts_by_id.get(event_id)
        if context is None:
            raise SystemExit("A model request has no matching Journal event.")
        text = _observed_text(
            get, execution, context, "request", "model_request"
        )
        if text is None:
            raise SystemExit("A submitted model request is unavailable.")
        request = json.loads(text)
        submitted = [
            {
                "name": message.get("tool_name"),
                "content": message.get("content"),
            }
            for message in request["messages"]
            if message["role"] == "tool"
        ]
        if submitted != submission["tool_results"]:
            raise SystemExit("Tool results differ from the submitted request.")
    print(
        f"Verified {len(expected)} tool results in recorded operations and model requests."
    )


def _observed_text(
    get: ReadResource,
    source: str,
    record: dict[str, Any],
    inline_field: str,
    content_field: str,
) -> str | None:
    """Return only complete text belonging to the exact recorded observation."""
    evidence = record[inline_field]
    if evidence["status"] == "available" and isinstance(evidence["text"], str):
        return evidence["text"]
    summary = next(
        (
            item
            for item in record.get("contents", [])
            if item["field"] == content_field and item["status"] == "available"
        ),
        None,
    )
    if summary is None:
        return None
    evidence = read_content(get, source, record["event_id"], summary)
    return evidence["text"] if evidence["status"] == "available" else None


if __name__ == "__main__":
    main()

"""Verify a replay trace against the original recorded recall slot."""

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
    """Resolve the exact recall slot and compare the outgoing fragment."""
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
                "Workbench token: "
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
    contexts = trace["context_use"]
    retrieval_id = trace["retrieval_event_id"]
    if retrieval_id is None:
        raise SystemExit("The recall event was not queued.")
    recall = get(f"events/{backend}/{retrieval_id}")
    if run is None:
        run = get(run_path)
    payload = recall["observation"]["payload"]
    if payload["kind"] != "retrieval":
        raise SystemExit("The recorded recall is not a retrieval event.")

    if (
        recall["observation"]["session_id"] != trace["session_id"]
        or run["session_id"] != trace["session_id"]
        or run["run_id"] != trace["run_id"]
        or recall["observation"].get("run_id") != run["run_id"]
    ):
        raise SystemExit(
            "The recall and model result do not share the replay task and session."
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
    if (
        recall["source_id"] != backend
        or run["source_id"] != execution
        or len(recorded_context["memories"]) != len(contexts)
    ):
        raise SystemExit(
            "The Journal could not verify the submitted memory set."
        )
    previous = -1
    for entry, observed in zip(
        contexts, recorded_context["memories"], strict=True
    ):
        position = entry["recall_position"]
        if type(position) is not int or not previous < position < len(
            payload["hits"]
        ):
            raise SystemExit(
                "The recorded recall does not contain that ordered slot."
            )
        previous = position
        hit = payload["hits"][position]
        sources = observed["sources"]
        if (
            len(sources) != 1
            or sources[0] is None
            or (
                sources[0]["source_id"],
                sources[0]["event_id"],
                sources[0]["position"],
            )
            != (backend, retrieval_id, position)
        ):
            raise SystemExit(
                "The Journal could not verify the recorded recall slot in context."
            )
        if hit["native_id"] != entry["native_id"]:
            raise SystemExit(
                "The native memory identity differs across the recorded evidence."
            )
        if (
            observed["injected"]
            != {"status": "available", "text": entry["text"]}
            or hit["text"] != entry["text"]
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
        f"Verified {len(contexts)} recalled fragments against the actual model context."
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
        submitted = _submitted_tool_results(request["messages"])
        if submitted != submission["tool_results"]:
            raise SystemExit("Tool results differ from the submitted request.")
    print(
        f"Verified {len(expected)} tool results in recorded operations and model requests."
    )


def _submitted_tool_results(
    messages: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Resolve each Chat Completions tool message against its preceding call."""
    calls: dict[str, str] = {}
    consumed: set[str] = set()
    results: list[dict[str, str]] = []
    for message in messages:
        if message["role"] == "assistant":
            for call in message.get("tool_calls", []):
                call_id = call["id"]
                if call_id in calls:
                    raise SystemExit(
                        "Ambiguous tool calls in the submitted request."
                    )
                calls[call_id] = call["function"]["name"]
        elif message["role"] == "tool":
            call_id = message.get("tool_call_id")
            content = message.get("content")
            if (
                type(call_id) is not str
                or call_id in consumed
                or call_id not in calls
                or type(content) is not str
            ):
                raise SystemExit(
                    "Unresolved tool result in the submitted request."
                )
            consumed.add(call_id)
            results.append({"name": calls[call_id], "content": content})
    return results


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

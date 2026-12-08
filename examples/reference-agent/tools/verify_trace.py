"""Verify a replay trace against the recall and the original Journal write."""

import argparse
import getpass
import json
import os
import urllib.request
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode


def _save_journal(
    get: Callable[[str], dict[str, Any]],
    backend: str,
    execution: str,
    run: dict[str, Any] | None,
    output: Path,
) -> None:
    """Use authenticated reads to save the Target's events at one boundary.

    The run can be absent even when the backend has write or recall evidence.
    Raise ValueError for mismatched pages or sources, or FileExistsError if
    the private output file cannot be published at a new path.
    """
    query = {"include_runs": "true", "limit": "100"}
    page = get(f"events/page?{urlencode(query)}")
    through = page["through"]
    events = page["events"]
    while page["next_cursor"] is not None:
        query["after"] = page["next_cursor"]
        page = get(f"events/page?{urlencode(query)}")
        if page["through"] != through:
            raise ValueError("Journal pages do not share a fixed boundary")
        events.extend(page["events"])
    if any(
        event["source_id"] not in (backend, execution) for event in events
    ) or (run is not None and run["source_id"] != execution):
        raise ValueError(
            "Journal evidence does not belong to the replay's registered sources"
        )

    with NamedTemporaryFile(
        mode="w", dir=output.parent, encoding="utf-8"
    ) as file:
        json.dump(
            {"events": events, "through": through, "run": run}, file, indent=2
        )
        file.write("\n")
        file.flush()
        os.link(file.name, output)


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
    token = os.environ.get("MEMSCOPE_READ_TOKEN")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path: str) -> dict[str, Any]:
        nonlocal token
        if not token:
            token = getpass.getpass("Workbench read token: ")
        request = urllib.request.Request(
            f"http://127.0.0.1:{args.port}/v1/{path}",
            headers={"Authorization": f"Bearer {token}"},
        )
        with opener.open(request, timeout=3) as response:
            payload: object = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError(f"Expected a JSON object from {path}")
        return payload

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
            run = get(run_path)
        except HTTPError as error:
            if error.code != HTTPStatus.NOT_FOUND:
                raise
            error.close()
        try:
            _save_journal(get, backend, execution, run, args.journal_output)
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
        or recall["observation"]["payload"].get("run_id") != run["run_id"]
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
    recorded_context = run["context"]
    recorded_slot = (
        recorded_context["retrieval"] if recorded_context is not None else None
    )
    if recorded_slot is None or (
        recorded_slot["source_id"] != backend
        or recall["source_id"] != backend
        or write["source_id"] != backend
        or run["source_id"] != execution
        or recorded_slot["event_id"] != retrieval_id
        or recorded_slot["position"] != position
        or recorded_slot["version_id"] != version_id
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
        == recorded_context["fragment"]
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
    tool_results = trace.get("tool_results", [])
    if tool_results:
        submitted = {
            (result["call_id"], result["content"])
            for request in trace.get("model_requests", [])
            for result in request["tool_results"]
            if result["call_id"] is not None
        }
        if any(
            (result["call_id"], result["content"]) not in submitted
            for result in tool_results
        ):
            raise SystemExit(
                "A Worker receipt could not be verified in the model requests."
            )
        print(
            f"Verified {len(tool_results)} Worker receipts in subsequent model requests."
        )
    print(json.dumps(trace["output"]))


if __name__ == "__main__":
    main()

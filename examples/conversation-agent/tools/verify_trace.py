"""Verify a replay trace against the recall and the original Journal write."""

import argparse
import getpass
import json
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import urlencode


def save_journal(
    get: Callable[[str], dict[str, Any]], run: dict[str, Any], output: Path
) -> None:
    """Save the replay source's Journal events at one pagination boundary."""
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
    if any(event["source_id"] != run["source_id"] for event in events):
        raise ValueError("Journal events do not belong to the replay source")

    with NamedTemporaryFile(mode="w", dir=output.parent, encoding="utf-8") as file:
        json.dump({"events": events, "through": through, "run": run}, file, indent=2)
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
    token = os.environ.get("MEMSCOPE_READ_TOKEN") or getpass.getpass(
        "Workbench read token: "
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path: str) -> dict[str, Any]:
        request = urllib.request.Request(
            f"http://127.0.0.1:{args.port}/v1/{path}",
            headers={"Authorization": f"Bearer {token}"},
        )
        with opener.open(request, timeout=3) as response:
            payload: object = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError(f"Expected a JSON object from {path}")
        return payload

    source = trace["source_id"]
    run_path = f"runs/{source}/{trace['run_id']}"
    run = None
    if args.journal_output is not None:
        run = get(run_path)
        save_journal(get, run, args.journal_output)

    assert trace["journal_delivery_confirmed"], "Journal delivery was incomplete"
    context = trace["context_use"]
    assert context is not None, "The model request did not verify the fragment"
    assert trace["retrieval_event_id"] is not None, "The recall event was not queued"
    recall = get(f"events/{source}/{trace['retrieval_event_id']}")
    position = context["recall_position"]
    version_id = recall["recall_versions"][position]
    assert version_id is not None, "The Journal could not verify the recalled version"
    version = get(f"memory-versions/{version_id}")
    write = get(f"events/{source}/{version['captured_by']}")
    if run is None:
        run = get(run_path)
    hit = recall["observation"]["payload"]["hits"][position]

    assert recall["observation"]["session_id"] == trace["session_id"]
    assert write["observation"]["session_id"] != trace["session_id"]
    assert recall["recall_versions"][position] == version["version_id"]
    assert write["observed_version_id"] == version_id
    assert write["observation"]["event_id"] != version_id
    assert hit["mutation_event_id"] == write["observation"]["event_id"]
    assert run["context"]["retrieval"]["version_id"] == version["version_id"]
    assert hit["native_id"] == context["native_id"] == version["native_id"]
    assert hit["text"] == context["text"] == version["text"], (
        "The outgoing fragment differs from the recorded recall or version"
    )
    assert write["observation"]["payload"]["text"] == version["text"]
    assert run["result"]["output"] == trace["output"]
    print(
        f"Verified recall position {position} against its original write and model context."
    )
    print(json.dumps(trace["output"]))


if __name__ == "__main__":
    main()

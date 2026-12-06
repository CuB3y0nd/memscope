"""Verify a replay trace against the recall and the original Journal write."""

import argparse
import getpass
import json
import os
import urllib.request
from pathlib import Path
from typing import Any


def main() -> None:
    """Resolve the exact references and compare the actual outgoing fragment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--port", type=int, default=5700)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    trace = json.loads(args.trace.read_text(encoding="utf-8"))
    assert trace["journal_delivery_confirmed"], "Journal delivery was incomplete"
    context = trace["context_use"]
    assert context is not None, "The model request did not verify the fragment"
    assert trace["retrieval_event_id"] is not None, "The recall event was not queued"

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
    recall = get(f"events/{source}/{trace['retrieval_event_id']}")
    position = context["recall_position"]
    version_id = recall["recall_versions"][position]
    assert version_id is not None, "The Journal could not verify the recalled version"
    version = get(f"memory-versions/{version_id}")
    write = get(f"events/{source}/{version['captured_by']}")
    run = get(f"runs/{source}/{trace['run_id']}")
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

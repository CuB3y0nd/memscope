"""Verify exact observed-version comparisons through HTTP and MCP."""

import copy
import json
import uuid

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    WireObject,
    captured_version,
    request,
    submit,
)

from cases.queries.mcp import rpc


def diff_request(before: str, after: str) -> WireObject:
    """Build the MCP comparison matching the HTTP argument order."""
    return {
        "name": "diff_memories",
        "arguments": {"before_version_id": before, "after_version_id": after},
    }


def verify_diff() -> None:
    """Check changed, unchanged, missing, and denied comparisons."""
    template = json.loads(FIXTURE.read_text(encoding="utf-8"))["events"][0]
    before = copy.deepcopy(template)
    before["event_id"] = str(uuid.uuid4())
    before["payload"]["native_id"] = "diff-record"
    before["payload"]["text"] = "shared\nold\nend\n"
    before["payload"]["native_times"] = {
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    after = copy.deepcopy(before)
    after["event_id"] = str(uuid.uuid4())
    after["payload"]["text"] = "shared\nnew\nend\n"
    after["payload"]["native_times"]["updated_at"] = "2026-01-02T00:00:00Z"
    unrelated = copy.deepcopy(before)
    unrelated["event_id"] = str(uuid.uuid4())
    unrelated["payload"]["native_id"] = "different-diff-record"
    unrelated["payload"].pop("native_times")
    submit([before, after, unrelated])
    before_id = captured_version(before["event_id"])
    after_id = captured_version(after["event_id"])
    unrelated_id = captured_version(unrelated["event_id"])

    path = f"memory-versions/{before_id}/diff/{after_id}"
    compared = request(path, token=READ_TOKEN)
    assert compared["before"]["version_id"] == before_id
    assert compared["after"]["version_id"] == after_id
    assert compared["before"]["captured_by"] == before["event_id"]
    assert compared["after"]["captured_by"] == after["event_id"]
    assert compared["text"] == {
        "changed": True,
        "segments": [
            {"status": "unchanged", "text": "shared\n"},
            {"status": "removed", "text": "old\n"},
            {"status": "added", "text": "new\n"},
            {"status": "unchanged", "text": "end\n"},
        ],
    }
    assert compared["native_times"] == {
        "created_at": {
            "before": "2026-01-01T00:00:00Z",
            "after": "2026-01-01T00:00:00Z",
            "changed": False,
        },
        "updated_at": {
            "before": "2026-01-01T00:00:00Z",
            "after": "2026-01-02T00:00:00Z",
            "changed": True,
        },
    }
    tool = rpc("tools/call", diff_request(before_id, after_id))["result"]
    assert tool["isError"] is False
    assert tool["structuredContent"] == compared
    assert json.loads(tool["content"][0]["text"]) == compared

    unchanged_path = f"memory-versions/{before_id}/diff/{unrelated_id}"
    unchanged = request(unchanged_path, token=READ_TOKEN)
    assert unchanged["before"]["native_id"] != unchanged["after"]["native_id"]
    assert unchanged["text"] == {
        "changed": False,
        "segments": [
            {"status": "unchanged", "text": before["payload"]["text"]}
        ],
    }
    assert unchanged["native_times"]["created_at"] == {
        "before": "2026-01-01T00:00:00Z",
        "after": None,
        "changed": True,
    }
    assert unchanged["native_times"]["updated_at"]["after"] is None
    same = request(
        f"memory-versions/{before_id}/diff/{before_id}", token=READ_TOKEN
    )
    assert same["text"]["changed"] is False
    assert same["native_times"]["created_at"]["changed"] is False

    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
        request(path, 401, token=token)
        rpc(
            "tools/call",
            diff_request(before_id, after_id),
            token=token,
            status=401,
        )
    missing = str(uuid.uuid4())
    for left, right in (
        (missing, after_id),
        (before_id, missing),
        (missing, missing),
    ):
        request(f"memory-versions/{left}/diff/{right}", 404, token=READ_TOKEN)
        result = rpc("tools/call", diff_request(left, right))["result"]
        assert result["isError"] is True
        assert result["structuredContent"] == {"error": "not_found"}
    print("Version Diff passed: text, native times, parity, and denial paths.")


if __name__ == "__main__":
    verify_diff()

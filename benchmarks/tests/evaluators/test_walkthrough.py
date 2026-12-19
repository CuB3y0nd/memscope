"""Exercise the two untrusted inputs to a desktop simulation."""

import json
from pathlib import Path

import httpx
import pytest

from benchmarks.walkthrough.desk import Desk, serve
from benchmarks.walkthrough.review import Row, assess
from benchmarks.walkthrough.screening import judgments


def test_only_the_launch_page_can_start_one_installed_run(
    tmp_path: Path,
) -> None:
    """Neither a foreign origin nor a repeated click may incur a new charge."""
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    with serve(desk, port=0) as url:
        address, secret = url.split("/#")
        with httpx.Client(base_url=address, trust_env=False) as client:
            assert client.get("/status").status_code == 403
            client.headers["Authorization"] = f"Bearer {secret}"
            request = {"scenario": "juniper", "controlled": True}
            assert client.post("/start", json=request).status_code == 403
            client.headers["Origin"] = address
            assert (
                client.post(
                    "/start", json={**request, "command": "ignored"}
                ).status_code
                == 400
            )
            assert not desk.ready.is_set()
            assert client.post("/start", json=request).status_code == 202
            assert (
                client.post(
                    "/start", json={**request, "controlled": False}
                ).status_code
                == 409
            )
            desk.progress("capture", "Saving notes")
            desk.progress("stopped", "Interrupted")
            status = client.get("/status").json()
            assert status["controlled"] and status["stopped_at"] == "capture"
            assert secret not in json.dumps(status)


def test_blind_review_preserves_bindings_and_requires_real_citations(
    tmp_path: Path,
) -> None:
    """Share a decision only for identical evidence and keep local bindings private."""
    reports = []
    for index, actual in enumerate(("one", "two", "one")):
        path = tmp_path / f"{index}.json"
        request = {
            "kind": "satisfies",
            "criterion": "Exactly one",
            "actual": [actual],
            "evidence": "record",
        }
        path.write_text(
            json.dumps(
                {
                    "pending": {
                        "request_sha256": str(index),
                        "requests": [request],
                    }
                }
            )
        )
        reports.append(path)

    def judge(rows: list[Row]) -> Row:
        assert len(rows) == 2 and "request_sha256" not in json.dumps(rows)
        return {
            "items": [
                {
                    "key": row["key"],
                    "status": "pass" if row["actual"] == ["one"] else "fail",
                    "why": "Count verified",
                    "witnesses": [0] if row["actual"] == ["one"] else [],
                }
                for row in reversed(rows)
            ]
        }

    result = assess(tuple(reports), judge)
    assert [item["request_sha256"] for item in result] == ["0", "1", "2"]
    assert (
        result[0]["decisions"]
        == result[2]["decisions"]
        != result[1]["decisions"]
    )
    with pytest.raises(ValueError, match="citation"):
        assess(
            tuple(reports),
            lambda _: {
                "items": [
                    {
                        "key": 0,
                        "status": "pass",
                        "witnesses": [1],
                        "why": "Bad citation",
                    }
                ]
            },
        )


def test_a_missing_review_is_never_counted_as_a_pass() -> None:
    """A partial reply, repeated key or ordinal from another batch invalidates the set."""
    reply: Row = {
        "faithful": [3],
        "unknown": [{"key": 7, "reason": "Missing qualifier"}],
        "distorted": [],
    }
    verdicts = judgments(reply, {3, 7})
    assert verdicts[3]["verdict"] == "faithful"
    assert verdicts[7]["verdict"] == "unknown"
    for invalid in ([], [3, 7], [2, 3], [3, 3], [True]):
        with pytest.raises(ValueError):
            judgments({**reply, "faithful": invalid}, {3, 7})

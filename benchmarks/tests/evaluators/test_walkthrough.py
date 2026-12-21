"""Exercise the two untrusted inputs to a desktop simulation."""

import json
from pathlib import Path

import httpx
import pytest

from benchmarks.evaluators.providers.credits import KimiProfile
from benchmarks.walkthrough.desk import Desk, render_answer, serve
from benchmarks.walkthrough.review import Row, assess
from benchmarks.walkthrough.screening import judgments
from benchmarks.walkthrough.subscription import _kimi_attempts


def test_unpriced_allowance_reads_exact_decimal_attempt_counters() -> None:
    """Core serializes usage counters as strings even when budgets use integers."""
    status: dict[str, object] = {
        "usage": [
            {"provider": "kimi", "attempts": "2"},
            {"provider": "codex", "attempts": "9"},
            {"provider": "kimi", "attempts": "1"},
        ]
    }
    assert _kimi_attempts(status) == 3
    for invalid in ("01", "+1", "1.0", "1e3"):
        with pytest.raises(ValueError, match="canonical decimal"):
            _kimi_attempts(
                {"usage": [{"provider": "kimi", "attempts": invalid}]}
            )


def test_kimi_roles_use_provider_supported_reasoning_efforts() -> None:
    """The membership model accepts low and high, but rejects medium."""
    model = "kimi-code/kimi-for-coding"
    KimiProfile(model, "low").rates()
    KimiProfile(model, "high").rates()
    with pytest.raises(ValueError, match="reasoning"):
        KimiProfile(model, "medium").rates()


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
            request = {"scenario": "juniper"}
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
            assert client.post("/start", json=request).status_code == 409
            desk.progress("capture", "Saving notes")
            desk.progress("stopped", "Interrupted")
            status = client.get("/status").json()
            assert status["conversation"] == "Replay interrupted"
            assert status["monitor"] == "Background checks paused"
            assert status["error"] == "Interrupted"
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


def test_finding_tracks_are_bound_to_their_own_conversation_and_run(
    tmp_path: Path,
) -> None:
    """Two simultaneous findings stay attached to different notes and outcomes."""
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    assert desk.select("maple")
    turns = [
        {"role": "operator", "session": "one", "text": "First note"},
        {"role": "operator", "session": "two", "text": "Second note"},
        {
            "role": "agent",
            "operation": "task",
            "session": "two",
            "text": "Assistant reply",
        },
        {
            "role": "agent",
            "operation": "save_note",
            "session": "one",
            "text": "Saved 1 memory.",
        },
    ]
    (tmp_path / "conversation.jsonl").write_text(
        "".join(json.dumps(turn) + "\n" for turn in turns)
    )
    desk.update(
        "capture",
        {
            "through": "12",
            "runs": {"two": {"id": "second", "source": "sdk", "through": "12"}},
            "saved": {"one": [{"source": "backend", "id": "exact-write"}]},
        },
    )
    desk.update("capture", {"through": "9", "runs": {}, "saved": {}})
    desk.update(
        "1",
        {
            "summary": "First discrepancy",
            "reference": "first/1",
            "session": "one",
            "stage": "investigate",
        },
    )
    desk.update(
        "2",
        {
            "summary": "Second discrepancy",
            "reference": "second/1",
            "session": "two",
            "stage": "queued",
        },
    )
    desk.update("1", {"stage": "decision"})
    status = desk.snapshot()
    findings = status["findings"]
    assert isinstance(findings, dict)
    assert (findings["1"]["stage"], findings["1"]["source_turn"]) == (
        "decision",
        0,
    )
    assert (findings["2"]["stage"], findings["2"]["source_turn"]) == (
        "queued",
        1,
    )
    transcript = status["turns"]
    assert isinstance(transcript, list)
    assert (
        "kind=run&id=second&source=sdk&through=12" in transcript[2]["timeline"]
    )
    assert transcript[3]["memories"] == [
        "http://127.0.0.1:5700/traces?trace=memory&observation=exact-write&observationSource=backend"
    ]
    assert all("session" not in turn for turn in transcript)


def test_replay_finding_leaves_comparisons_in_the_workbench(
    tmp_path: Path,
) -> None:
    """A replay publishes finding status without duplicating experiment evidence."""
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    assert desk.select("maple")
    desk.update(
        "1",
        {
            "summary": "Source discrepancy",
            "stage": "proposed",
            "reference": "first/1",
            "replacement": "Proposed text",
            "answers": ["Comparison body"],
        },
    )
    findings = desk.snapshot()["findings"]
    assert isinstance(findings, dict)
    assert findings["1"] == {
        "summary": "Source discrepancy",
        "stage": "proposed",
        "summary_url": "http://127.0.0.1:5700/findings?finding=first%2F1",
    }


def test_answer_markdown_renders_text_without_active_html_or_images() -> None:
    """Treat model output as text with formatting inside the private replay."""
    output = render_answer(
        "**Only the cover page**\n\n- Item\n"
        '\n<img src="https://example.com/pixel">\n'
        "\n![pixel](https://example.com/pixel)\n"
        "\n[invalid](javascript:alert(1))"
    )
    assert "<strong>Only the cover page</strong>" in output
    assert "<li>Item</li>" in output
    assert "<img " not in output
    assert 'href="javascript:' not in output
    assert "&lt;img" in output

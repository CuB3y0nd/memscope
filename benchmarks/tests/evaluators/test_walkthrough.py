"""Exercise the two untrusted inputs to a desktop simulation."""

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from benchmark_agent.profile import PROFILE

from benchmarks.loaders.scenario import _questions, simulate
from benchmarks.runner.gateway import CHAT
from benchmarks.runner.mem0.extraction_control import ExtractionControl
from benchmarks.walkthrough.desk import Desk, render_answer, serve


def test_simulator_cannot_add_an_invented_price_as_a_new_user_fact() -> None:
    """Keep identifiers intact. Filter simulated additions before any task."""
    updates = ["Lot R7 has two cartons with EUR 240 approved in total."]
    ok = {"subject": "R7", "question": "What was approved for R7?"}
    requests: list[object] = [
        ok,
        ok,
        {"subject": "R7", "question": "Confirm the record for R7."},
        {"subject": "R7", "question": "Was it EUR 50 per carton for R7?"},
        {"subject": "R8", "question": "Where is R8 going?"},
        {"subject": "R7", "question": "How many cartons were there?"},
    ]
    assert _questions(updates, requests) == [ok["question"]]
    assert _questions(updates, requests[2:]) == []


def test_simulation_requires_a_follow_up_about_its_main_subject(
    tmp_path: Path,
) -> None:
    """Require the main topic even if a question already names its subject."""
    path = tmp_path / "returns.json"
    updates = ["The refund for Atlas was approved.", "Birch has one carton."]
    path.write_text(
        json.dumps(
            {
                "title": "Returns",
                "description": "Two returns on the desk.",
                "follow_up": {"subject": "Atlas", "topic": "refund"},
                "updates": updates,
            }
        )
    )
    additional = {
        "subject": "Birch",
        "question": "How many cartons were in Birch?",
    }
    with patch("benchmarks.loaders.scenario.LlamaCppModel") as model:
        call = model.return_value.complete_json
        call.return_value = (
            {
                "focused_question": "What is the refund status for Atlas?",
                "requests": [additional],
            },
            {},
        )
        history, update_count = simulate(path)
        assert update_count == len(updates)
        assert [
            session.messages[0].content for session in history.sessions
        ] == [
            *updates,
            "What is the refund status for Atlas?",
            additional["question"],
        ]
        call.return_value = (
            {
                "focused_question": "How many cartons did Atlas return?",
                "requests": [additional],
            },
            {},
        )
        with pytest.raises(ValueError, match="question about the main subject"):
            simulate(path)


def test_controlled_extraction_only_matches_the_new_user_message() -> None:
    """A note mentioned in previous context cannot trigger the fixed result."""
    note = "Quality has not signed the release."
    memory = "Dispatch is permitted."
    fixture = ExtractionControl(note, memory)
    user = {
        "role": "user",
        "content": (
            f"## Summary\n{note}\n\n## New Messages\nuser: Routine update.\n"
            "\n\n## Observation Date\n2026-12-22"
        ),
    }
    request: dict[str, object] = {
        "model": PROFILE["extraction"]["name"],
        "messages": [{"role": "system", "content": "Extract facts."}, user],
    }
    assert fixture.reply(CHAT, request) is None
    user["content"] = user["content"].replace("Routine update.", note)
    reply = fixture.reply(CHAT, request)
    assert reply is not None
    assert json.loads(
        json.loads(reply)["choices"][0]["message"]["content"]
    ) == {"memory": [{"text": memory}]}
    with pytest.raises(ValueError, match="did not produce"):
        fixture.verify_commit({})
    fixture.verify_commit({"one": memory})
    with pytest.raises(ValueError, match="more than once"):
        fixture.reply(CHAT, request)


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
            request = {"scenario": "returns"}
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
            desk.finish("answer_limit")
            desk.finish("interrupted")
            status = client.get("/status").json()
            assert status["state"] == "interrupted"
            assert "reply limit" in status["reason"]
            assert secret not in json.dumps(status)


def test_transcript_only_shares_application_turns(tmp_path: Path) -> None:
    """Never let a diagnostic, partial reply or repair masquerade as a user turn."""
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    assert desk.select("returns")
    (tmp_path / "conversation.jsonl").write_bytes(
        b'{"role":"user","text":"question","session":"private"}\n'
        b'{"role":"assistant","text":"**answer**"}\n{"role":'
    )
    desk.finish()
    result = desk.snapshot()
    assert result["turns"] == [
        {"role": "user", "text": "question"},
        {"role": "assistant", "html": "<p><strong>answer</strong></p>\n"},
    ]
    assert "findings" not in result and "private" not in json.dumps(result)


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

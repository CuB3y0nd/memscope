"""Exercise the two untrusted inputs to a desktop simulation."""

import json
from pathlib import Path

import httpx

from benchmarks.walkthrough.desk import Desk, render_answer, serve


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
            desk.finish(interrupted=True)
            status = client.get("/status").json()
            assert status["state"] == "interrupted"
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

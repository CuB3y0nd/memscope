"""Exact dependency playback fails closed on divergence or missing calls."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pytest
from benchmark_agent.model.bash import RecordedBash, SandboxError
from benchmark_agent.profile import PROFILE

from benchmarks.runner.gateway import CHAT
from benchmarks.runner.model_recording import Playback, replay_model_calls


@pytest.mark.parametrize("diverge", [False, True])
def test_replay_model_socket_matches_original_request(diverge: bool) -> None:
    """An altered call cannot obtain a reply or retry the same recording."""
    request = {"model": PROFILE["answer"]["name"], "messages": []}
    reply = {"choices": [{"message": {"content": "Evergreen"}}]}
    playback = Playback.parse(
        [{"route": CHAT, "request": request, "response": reply}]
    )
    with (
        TemporaryDirectory(prefix="replay-test-") as directory,
        replay_model_calls(Path(directory) / "model.sock", playback) as model,
        httpx.Client(
            base_url="http://recording",
            transport=httpx.HTTPTransport(uds=str(model.address)),
        ) as client,
    ):
        if diverge:
            assert (
                client.post(
                    CHAT, json={**request, "messages": ["changed"]}
                ).status_code
                == 409
            )
            assert client.post(CHAT, json=request).status_code == 409
            with pytest.raises(ValueError, match="was not reproduced"):
                playback.finish()
        else:
            assert client.post(CHAT, json=request).json() == reply
            playback.finish()


def test_recorded_bash_returns_only_the_bound_output(tmp_path: Path) -> None:
    """The normal tool receives the retained answer, without a live executor."""
    recording = tmp_path / "tool.json"
    recording.write_text(
        json.dumps(
            {"calls": [{"command": "printf Evergreen", "output": "Evergreen"}]}
        )
    )
    correct = RecordedBash(recording)
    assert asyncio.run(correct.invoke("printf Evergreen")) == "Evergreen"
    correct.finish()
    wrong = RecordedBash(recording)
    with pytest.raises(SandboxError, match="differs"):
        asyncio.run(wrong.invoke("printf otherwise"))
    with pytest.raises(SandboxError, match="was not reproduced"):
        wrong.finish()

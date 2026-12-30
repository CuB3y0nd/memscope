"""Exact dependency playback fails closed on divergence or missing calls."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pytest
from benchmark_agent.memory.context import RecallPolicy, RecordedRecall
from benchmark_agent.model.bash import RecordedBash, SandboxError
from benchmark_agent.profile import PROFILE

from benchmarks.repair.original import _matches_frame, recorded_recall
from benchmarks.runner.gateway import CHAT
from benchmarks.runner.model_recording import Playback, replay_model_calls


def test_only_the_application_frame_matches_a_recorded_task() -> None:
    """A plain-text change notice must not stop replay of another task."""
    frame: dict[str, object] = {
        "request_id": "recorded-task",
        "question": "What rate applies?",
    }
    for source, matches in (
        ("A correction suspends the surcharge.", False),
        (json.dumps({**frame, "request_id": "another-task"}), False),
        (json.dumps(frame), True),
    ):
        row: dict[str, object] = {
            "observation": {
                "payload": {"input": {"status": "available", "text": source}}
            }
        }
        assert _matches_frame(row, frame) is matches


@pytest.mark.parametrize("slots", [[], [0, 2]])
def test_replay_respects_the_recorded_subset(
    tmp_path: Path, slots: list[int]
) -> None:
    """Keep unsubmitted hits in recall evidence without forwarding them."""
    hits = [
        {"native_id": "first", "text": "A possibility"},
        {"native_id": "second", "text": "A claim under review"},
        {"native_id": "third", "text": "An independent observation"},
    ]
    search = {
        "source_id": "backend",
        "event_id": "retrieval",
        "query": "What changed?",
        "hits": hits,
    }
    origins = [
        {"source_id": "backend", "event_id": "retrieval", "position": slot}
        for slot in slots
    ]
    fragments = [
        {
            "injected": {"status": "available", "text": hits[position]["text"]},
            "sources": [origin],
        }
        for position, origin in zip(slots, origins, strict=True)
    ]
    run: dict[str, object] = {
        "recalls": {"truncated": False, "searches": [search]},
        "contexts": [{"memories": fragments}],
    }
    selection = recorded_recall(run, "backend", "What changed?")
    path = tmp_path / "recall.json"
    path.write_text(
        json.dumps({"hits": selection.hits, "slots": selection.slots})
    )
    frozen = RecordedRecall.read(path)
    native = [{"id": hit["native_id"], "memory": hit["text"]} for hit in hits]
    content, placements = frozen.assemble(
        {"results": native}, RecallPolicy(), requires_recall=False
    )
    assert [entry.position for entry in placements] == slots
    assert "A claim under review" not in content
    assert bool(content) is bool(slots)
    assert not frozen.includes("second", "A claim under review")
    assert frozen.includes("third", "An independent observation") == (
        2 in slots
    )
    native[1]["memory"] = "Changed even though it was not submitted"
    with pytest.raises(ValueError, match="native recall differs"):
        frozen.assemble(
            {"results": native}, RecallPolicy(), requires_recall=False
        )
    if origins:
        origins[0]["event_id"] = "other"
        with pytest.raises(ValueError, match="verified recall slot"):
            recorded_recall(run, "backend", "What changed?")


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

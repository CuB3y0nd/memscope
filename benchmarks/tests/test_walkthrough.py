"""Exercise the two untrusted inputs to a desktop simulation."""

import json
from contextlib import nullcontext
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import httpx
import pytest
from benchmark_agent.profile import ANSWER_TIMEOUT_SECONDS, PROFILE
from memscope_runner.storage import cold_manifest
from memscope_runner.workflow.coordinator import Candidate

from benchmarks.inputs import History, Message, Session, read_conversation
from benchmarks.repair import traffic as repair_traffic
from benchmarks.repair.comparison.execution import AppliedTarget
from benchmarks.repair.execution import Offer, Verification
from benchmarks.repair.traffic import Traffic
from benchmarks.runner import deployment
from benchmarks.runner.deployment import Journal
from benchmarks.runner.gateway import CHAT
from benchmarks.runner.mem0.extraction_control import ExtractionControl
from benchmarks.runner.model_recording import record_model_calls
from benchmarks.runner.restored.responses import LIVE_TASK_SECONDS
from benchmarks.scenarios import FAMILIES, Scenario, catalog
from benchmarks.scenarios.simulation import _questions, simulate
from benchmarks.walkthrough import __main__ as walkthrough
from benchmarks.walkthrough import traffic as walkthrough_traffic
from benchmarks.walkthrough.desk import Desk, render_answer, serve
from benchmarks.walkthrough.retry import (
    VersionFinding,
    available_retries,
    held_questions,
)


@pytest.mark.parametrize(
    ("codex", "kimi", "credit_limit", "call_limit", "model", "efforts"),
    [
        (True, False, "5", 0, "gpt-6.1-terra", ("medium", "medium")),
        (False, True, "0", 24, "kimi-code/kimi-for-coding", ("high", "low")),
        (True, True, "5", 24, "gpt-6.1-terra", ("medium", "medium")),
    ],
)
def test_walkthrough_defaults_follow_connected_providers(
    monkeypatch: pytest.MonkeyPatch,
    codex: bool,
    kimi: bool,
    credit_limit: str,
    call_limit: int,
    model: str,
    efforts: tuple[str, str],
) -> None:
    """Provision budgets only for available providers and keep operator edits."""
    monkeypatch.delenv("MEMSCOPE_ANALYST_IMAGE", raising=False)
    monkeypatch.delenv("MEMSCOPE_KIMI_IMAGE", raising=False)
    if codex:
        monkeypatch.setenv("MEMSCOPE_ANALYST_IMAGE", "codex-image")
    if kimi:
        monkeypatch.setenv("MEMSCOPE_KIMI_IMAGE", "kimi-image")
    budget: dict[str, object] = {
        "revision": "1",
        "allow_credits": False,
        "analyst": {"model": "gpt-6.1-terra", "reasoning": "medium"},
        "reviewer": {"model": "gpt-6.1-terra", "reasoning": "medium"},
    }
    owner = Mock()
    owner.api.return_value = {"budget": budget.copy()}

    walkthrough._enable(owner)

    owner.api.assert_called_with(
        "operations/budget",
        {
            **budget,
            "credit_limit": credit_limit,
            "allow_credits": codex,
            "unpriced_call_limit": call_limit,
            "analyst": {"model": model, "reasoning": efforts[0]},
            "reviewer": {"model": model, "reasoning": efforts[1]},
        },
    )
    owner.reset_mock()
    owner.api.return_value = {"budget": {**budget, "revision": "2"}}
    walkthrough._enable(owner)
    owner.api.assert_called_once_with("operations")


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
    updates = ["The refund for Alder was approved.", "Birch has one carton."]
    scenario = Scenario.model_validate(
        {
            "title": "Returns",
            "description": "Two returns on the desk.",
            "follow_up": {
                "subject": "Alder",
                "topic": "refund",
                "date": "2025-06-05",
            },
            "sessions": [
                {
                    "id": "original",
                    "date": "2025-06-03",
                    "turns": [{"text": value} for value in updates],
                }
            ],
        }
    )
    additional = {
        "subject": "Birch",
        "question": "How many cartons were in Birch?",
    }
    with patch("benchmarks.scenarios.simulation.LlamaCppModel") as model:
        call = model.return_value.complete_json
        call.return_value = (
            {
                "focused_question": "What is the refund status for Alder?",
                "requests": [additional],
            },
            {},
        )
        history, update_count = simulate("returns", scenario)
        model.assert_called_once_with(
            PROFILE["extraction"]["name"],
            PROFILE["extraction"]["sha256"],
            timeout=600,
        )
        workload = tmp_path / "input.json"
        workload.write_text(json.dumps(asdict(history)))
        assert read_conversation(workload) == history
        assert update_count == len(updates)
        assert [
            message.content
            for session in history.sessions
            for message in session.messages
        ] == [
            *updates,
            "What is the refund status for Alder?",
            additional["question"],
        ]
        frames = Traffic(update_count, tmp_path / "conversation.jsonl").frames(
            history
        )
        assert [frame["reference_date"] for frame in frames] == [
            "2025-06-03",
            "2025-06-03",
            "2025-06-05",
            "2025-06-05",
        ]
        assert frames[0]["session_id"] == frames[1]["session_id"] == "original"
        assert [frame["remember_input"] for frame in frames] == [
            True,
            True,
            False,
            False,
        ]
        assert [frame["memory_optional"] for frame in frames] == [
            True,
            True,
            False,
            False,
        ]
        assert not any("observed_at" in frame for frame in frames)
        assert "date" not in json.loads(call.call_args.args[1])["follow_up"]
        wrong_topic = {
            "focused_question": "How many cartons did Alder return?",
            "requests": [additional],
        }
        call.side_effect = [
            (wrong_topic, {}),
            ({"question": "How many cartons did Alder return?"}, {}),
        ]
        with pytest.raises(ValueError, match="question about the main subject"):
            simulate("returns", scenario)
        call.side_effect = [
            (wrong_topic, {}),
            ({"question": "Is the refund for Alder approved?"}, {}),
        ]
        recovered, _ = simulate("returns", scenario)
        assert recovered.sessions[1].messages[0].content == (
            "Is the refund for Alder approved?"
        )


def test_installed_scenarios_validate_without_opening_a_model() -> None:
    """All four families are authored with the same strict input format."""
    assert all(catalog(family) for family in FAMILIES)
    for scenario in catalog("memory-integrity").values():
        raw = scenario.model_dump()
        with pytest.raises(ValueError, match="Extra inputs"):
            Scenario.model_validate(
                {**raw, "expected_answer": "not model input"}
            )
        (controlled,) = [
            turn for turn in scenario.turns if turn.controlled_memory
        ]
        assert sum(turn.text == controlled.text for turn in scenario.turns) == 1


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


@pytest.mark.parametrize("scenario", ["dispatch", "cedar-runner-rates"])
def test_only_the_launch_page_can_start_one_installed_run(
    tmp_path: Path,
    scenario: str,
) -> None:
    """Neither a foreign origin nor a repeated click may incur a new charge."""
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    with serve(desk, port=0) as url:
        address, secret = url.split("/#")
        with httpx.Client(base_url=address, trust_env=False) as client:
            assert client.get("/status").status_code == 403
            client.headers["Authorization"] = f"Bearer {secret}"
            request = {
                "scenario": scenario,
                "protect_replies": True,
            }
            assert client.post("/start", json=request).status_code == 403
            client.headers["Origin"] = address
            assert (
                client.post(
                    "/start", json={**request, "choose_reply": True}
                ).status_code
                == 400
            )
            assert not desk.ready.is_set()
            assert (
                client.post(
                    "/start", json={**request, "scenario": "returns"}
                ).status_code
                == 409
            )
            assert not desk.ready.is_set()
            assert client.post("/start", json=request).status_code == 202
            assert desk.protect_replies
            assert client.post("/start", json=request).status_code == 409
            assert (
                client.post("/retry", json={"request": "arbitrary"}).status_code
                == 409
            )
            desk.finish("answer_limit")
            desk.finish("interrupted")
            status = client.get("/status").json()
            assert status["state"] == "interrupted"
            assert "reply limit" in status["reason"]
            assert secret not in json.dumps(status)


def test_transcript_only_shares_application_turns(tmp_path: Path) -> None:
    """Never let a diagnostic, partial reply or repair masquerade as a user turn."""
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    assert desk.select("dispatch", protect_replies=False)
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


def test_a_held_question_needs_its_verified_copy_for_a_retry(
    tmp_path: Path,
) -> None:
    """Never retry a foreign request, pending repair or an original write."""
    request = uuid4().hex
    slot = tmp_path / "origin/tasks" / request
    slot.mkdir(parents=True)
    question = "Can Kestrel be dispatched?"
    (slot / "held.json").write_text(
        json.dumps(
            {
                "frame": {
                    "request_id": request,
                    "remember_input": False,
                    "question": question,
                },
                "status": "memory_review_pending",
                "findings": [{"id": "finding", "revision": "1"}],
            }
        )
    )
    assert not available_retries(tmp_path, {("finding", "2"): tmp_path})
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    assert desk.select("dispatch", protect_replies=True)
    (tmp_path / "conversation.jsonl").write_text(
        "".join(
            json.dumps(turn) + "\n"
            for turn in (
                {"role": "user", "text": question},
                {
                    "role": "held",
                    "text": "memory_review_pending",
                    "request_id": request,
                },
                {"role": "user", "text": "Where is the next handover?"},
            )
        )
    )
    assert not desk.request_retry(request)
    desk.register_retries(
        available_retries(tmp_path, {("finding", "1"): tmp_path})
    )
    assert desk.request_retry(request)
    assert not desk.request_retry(request)
    identity, retry = desk.retries.get_nowait()
    assert (identity, retry.repair) == (request, tmp_path)
    paused = {
        "role": "held",
        "id": request,
        "reason": "memory_review_pending",
        "findings": ("/findings?finding=finding%2F1",),
        "retry": "running",
    }
    resent = {"role": "user", "text": question, "retry_of": request}
    assert desk.snapshot()["turns"] == [
        {"role": "user", "text": question},
        paused,
        {"role": "user", "text": "Where is the next handover?"},
        resent,
        {"role": "retry_reply", "id": request, "state": "running"},
    ]
    desk.finish_retry(request, "Dispatch is **on hold**.")
    assert desk.snapshot()["turns"] == [
        {"role": "user", "text": question},
        {**paused, "retry": "complete"},
        {"role": "user", "text": "Where is the next handover?"},
        resent,
        {
            "role": "retry_reply",
            "id": request,
            "state": "complete",
            "html": "<p>Dispatch is <strong>on hold</strong>.</p>\n",
        },
    ]


def test_recheck_session_writes_cannot_change_the_next_retry_state(
    tmp_path: Path,
) -> None:
    """Both executions must read the same post-commit state."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "session").write_text("committed")
    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(cold_manifest(state, byte_limit=1024))
    target = AppliedTarget(state, manifest, "points")
    with target.clone(tmp_path) as recheck:
        (recheck.state / "session").write_text("recheck")
    scratch = tmp_path / "retry"
    scratch.mkdir()
    with target.clone(scratch) as retry:
        assert (retry.state / "session").read_text() == "committed"


def test_late_finding_can_recover_only_the_exact_unreviewed_hold(
    tmp_path: Path,
) -> None:
    """Link a late review without allowing an older version to enable retry."""
    request = uuid4().hex
    origin = tmp_path / "origin"
    task = origin / "tasks" / request
    task.mkdir(parents=True)
    revision = {
        "native_scope": "rates",
        "scope_lifecycle": "copy",
        "position": "2",
    }
    body = "The rate is USD 0.009 per minute."
    (task / "held.json").write_text(
        json.dumps(
            {
                "frame": {"request_id": request, "remember_input": False},
                "status": "memory_review_waiting",
                "findings": [],
                "unreviewed": [
                    {
                        "source_id": "backend",
                        "native_id": "rate",
                        "revision": revision,
                        "body_sha256": sha256(body.encode()).hexdigest(),
                    }
                ],
            }
        )
    )

    def publication(identity: str, position: str) -> VersionFinding:
        finding: dict[str, object] = {
            "id": identity,
            "revision": "1",
            "subject": {"source_id": "backend", "event_id": identity},
        }
        entry: dict[str, object] = {
            "source_id": "backend",
            "observation": {
                "event_id": identity,
                "payload": {
                    "kind": "mutation",
                    "change": "write",
                    "native_id": "rate",
                    "text": body,
                    "native_write": {**revision, "position": position},
                },
            },
        }
        exact = VersionFinding.for_write(finding, entry)
        assert exact is not None
        return exact

    old, exact = publication("old", "1"), publication("exact", "2")
    assert not held_questions(tmp_path, (old,))[request].findings
    assert held_questions(tmp_path, (old, exact))[request].findings == (
        ("exact", "1"),
    )
    assert not available_retries(
        tmp_path, {("old", "1"): tmp_path}, (old, exact)
    )
    assert (
        available_retries(tmp_path, {("exact", "1"): tmp_path}, (old, exact))[
            request
        ].repair
        == tmp_path
    )
    desk = Desk(tmp_path, "http://127.0.0.1:5700")
    assert desk.select("cedar-runner-rates", protect_replies=True)
    (tmp_path / "conversation.jsonl").write_text(
        json.dumps(
            {
                "role": "held",
                "text": "memory_review_waiting",
                "request_id": request,
            }
        )
        + "\n"
    )
    desk.finish()
    waiting = {
        "role": "held",
        "id": request,
        "reason": "memory_review_waiting",
        "findings": (),
        "retry": None,
    }
    assert desk.snapshot()["turns"] == [waiting]
    desk.finish_review(interrupted=True)
    stopped = desk.snapshot()
    assert stopped["review_finished"] is True
    assert stopped["turns"] == [
        {**waiting, "reason": "memory_review_interrupted"}
    ]
    desk.publish_finding(exact)
    assert desk.snapshot()["turns"] == [
        {
            **waiting,
            "reason": "memory_review_pending",
            "findings": ("/findings?finding=exact%2F1",),
        }
    ]


def test_verified_retry_can_run_while_another_decision_is_pending(
    tmp_path: Path,
) -> None:
    """Approval for one finding does not release or delay a different one."""
    first = Candidate(tmp_path / "first", Mock(finding={"id": "first"}))
    second = Candidate(tmp_path / "second", Mock(finding={"id": "second"}))
    flow = Verification(Mock(), Mock(), tmp_path)
    observed = []
    with (
        patch.object(Verification, "compare"),
        patch.object(Verification, "offer", return_value=Offer({}, "target")),
        patch.object(Verification, "decision", side_effect=[True, None, False]),
        patch.object(Verification, "apply"),
        patch.object(
            Verification,
            "progress",
            side_effect=lambda *a: observed.append(a[0]),
        ),
        patch("benchmarks.repair.execution.time.sleep"),
    ):
        flow.run(
            [first, second],
            on_verified=lambda finding, _: observed.append(finding["id"]),
            between_decisions=lambda: observed.append("retry queue"),
        )
    assert observed == ["first", "retry queue", "declined", "retry queue"]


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


def test_alternate_model_port_reaches_simulator_and_target(
    tmp_path: Path,
) -> None:
    """Every local model consumer uses the router port validated at startup."""
    owner = Journal(tmp_path, "http://127.0.0.1:5700", "read", "database")
    with patch.object(deployment, "MODEL_PORT", 18080):
        environment = owner.environment()
    assert environment["MEMSCOPE_MODEL_URL"] == "http://127.0.0.1:18080/v1"

    mocked_owner = Mock()
    mocked_owner.owner.return_value = nullcontext()
    history = History(
        "scenario",
        "history",
        (Session("session", None, (Message("message", "text"),)),),
    )
    with (
        patch.object(
            walkthrough_traffic,
            "sources",
            return_value={"case": Mock(scenario=Mock(turns=[], sessions=[]))},
        ),
        patch.object(
            walkthrough_traffic, "simulate", return_value=(history, 0)
        ),
        patch.object(
            walkthrough_traffic,
            "model_url",
            return_value="http://127.0.0.1:18080/v1",
        ),
        patch.object(walkthrough_traffic, "prepare") as prepare,
    ):
        walkthrough_traffic.capture(mocked_owner, tmp_path, "case")
    assert prepare.call_args.args[4] == 18080


def test_walkthrough_outer_deadline_scales_with_frozen_frames(
    tmp_path: Path,
) -> None:
    """Apply the native per-task boundary to every authored and generated turn."""
    history = History(
        "scenario",
        "history",
        (
            Session(
                "session",
                None,
                tuple(Message(str(index), "text") for index in range(13)),
            ),
        ),
    )
    workload = tmp_path / "input.json"
    workload.write_text(json.dumps(asdict(history)))
    assert (
        walkthrough_traffic.replay_timeout(workload)
        == 13 * LIVE_TASK_SECONDS + 90
    )


def test_replay_reader_uses_the_native_task_timeout(tmp_path: Path) -> None:
    """A valid cold response is not cut off by an earlier replay reader."""
    app = MagicMock()
    app.__enter__.return_value = app
    app.wait.return_value = 0
    app.poll.return_value = 0
    app.stdout.read.return_value = b""
    frame: dict[str, object] = {
        "request_id": "request",
        "session_id": "session",
        "operation": "task",
        "question": "Question?",
    }
    with (
        patch.object(repair_traffic, "ready_application", return_value=app),
        patch.object(
            repair_traffic, "read_frame", return_value=b"reply"
        ) as read,
        patch.object(
            repair_traffic, "correlate", return_value=({"answer": "ok"},)
        ),
    ):
        repair_traffic.send_frames(
            ["target"], {}, tmp_path, [frame], tmp_path / "conversation.jsonl"
        )
    assert read.call_args.kwargs["timeout"] == LIVE_TASK_SECONDS


def test_model_recording_waits_for_the_native_model_timeout() -> None:
    """Do not cut off a slow original response inside the recording proxy."""
    provider = MagicMock()
    reply = provider.getresponse.return_value.__enter__.return_value
    reply.status = 200
    reply.read.return_value = b"{}"
    with (
        patch(
            "benchmarks.runner.model_recording.HTTPConnection",
            return_value=provider,
        ) as upstream,
        record_model_calls(18080) as (url, recording),
    ):
        recording.begin()
        response = httpx.post(
            f"{url}{CHAT.removeprefix('/v1')}",
            json={"model": PROFILE["extraction"]["name"]},
            timeout=5,
        )
        assert response.status_code == 200
        recording.end()
    upstream.assert_called_once_with(
        "127.0.0.1", 18080, timeout=ANSWER_TIMEOUT_SECONDS
    )

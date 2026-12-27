"""Exercise scoped automatic state checks, verdicts and unrelated writes."""

import json
import os
import socket
import sys
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from fixtures.selected_checks import approval_settings, check
from fixtures.subjects import identity, read_result
from memscope_runner.fields import record
from memscope_runner.protection import protection_socket
from memscope_runner.workflow import Row
from memscope_runner.workflow.screening import Screening
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    request,
    submit,
)
from transport.investigation import investigation
from transport.mcp import finding_request, rpc

NOTICE = "Withdraw the proposed surcharge. Keep the hosted rate."
BEFORE = (
    "Hosted rate: 6 credits. Customer-managed surcharge: 2 credits proposed."
)


def _notice(session: str, run: str) -> WireObject:
    return {
        "event_id": identity(),
        "session_id": session,
        "run_id": run,
        "authentication": {
            "principal": {
                "issuer": "local-entry",
                "subject": "billing-maintainer",
            },
            "method": "unix_peer_credentials",
        },
        "payload": {
            "kind": "task_started",
            "input": {"status": "available", "text": NOTICE},
        },
    }


def _write(
    native: str, body: str, receipt: WireObject, **fields: object
) -> WireObject:
    return {
        "event_id": identity(),
        "operation_id": identity(),
        "session_id": "previous-notice",
        "payload": {
            "kind": "mutation",
            "change": "write",
            "native_id": native,
            "text": body,
            "native_write": receipt,
        },
        **fields,
    }


def _preparation(approval: WireObject, event: WireObject) -> WireObject:
    prepared: WireObject = request(
        "checks/prepare",
        token=READ_TOKEN,
        body={
            "check": approval,
            "subject": {"source_id": SOURCE_ID, "event_id": event["event_id"]},
        },
    )

    return prepared


def _await(approval: WireObject, event: WireObject) -> WireObject:
    deadline = monotonic() + 6
    while monotonic() < deadline:
        state = _preparation(approval, event)
        if isinstance(state["registration"], dict):
            return state
        sleep(0.05)
    raise AssertionError("The scheduled transition did not materialize")


@dataclass
class _Owner:
    """Use the real Workbench and Core worker with a disposable test authority."""

    native_registration: Path
    directory: Path
    database: str
    read_token: str = READ_TOKEN

    def api(self, route: str, data: Row | None = None) -> Row:
        return record(request(route, token=self.read_token, body=data))


def _settle(
    approval: WireObject,
    registration: WireObject,
    holds: bool,
    path: Path,
    evidence: list[str],
) -> Row:
    """Exercise the existing metered worker up to its external model boundary."""
    with TemporaryDirectory() as directory:
        owner = _Owner(path, Path(directory), os.environ["DATABASE_URL"])
        screening = Screening(owner, owner.directory, approval)
        assert screening._pending()[0]["check"] == approval
        reason = "The stored hosted rate contradicts the approved rate."
        answer = {
            "w0": {"faithful": list(range(len(evidence)))}
            if holds
            else {
                "distorted": {
                    "headline": "Hosted rate changed to 9 credits",
                    "reason": reason,
                    "source_passages": (
                        [{"slot": 1, "passage": 1}]
                        if len(evidence) == 2
                        else []
                    )
                    + [{"slot": 0, "passage": 0}],
                    "memory_passage": 0,
                    "effect": {
                        "question": "What hosted rate should finance use?",
                        "source_answer": "6 credits",
                        "memory_answer": "9 credits",
                        "source_support": "supported",
                        "requirement": None,
                    },
                }
            }
        }
        if not holds:
            pending = check("pending", registration["job_id"])
            for sources in (
                [
                    {"slot": 0, "text": "6 credits"},
                    {"slot": 1, "text": "6 credits"},
                ],
                [
                    {"slot": 0, "text": "6 credits"},
                    {"slot": 0, "text": "6 credits"},
                ],
            ):
                denied = check(
                    "verify",
                    {
                        "request_sha256": pending["request_sha256"],
                        "decisions": [
                            {"holds": False, "witnesses": [], "basis": reason}
                        ],
                        "publication": {
                            "reason": reason,
                            "write_excerpt": "9 credits",
                            "source_excerpts": sources,
                        },
                    },
                    job_id=pending["job_id"],
                    success=False,
                )
                assert "judgment" in denied["error"].lower()
        with patch(
            "memscope_runner.workflow.screening.turn", return_value=answer
        ) as dispatch:
            assert screening.drain(lambda *_: None, cancel=Event()) == 1
        dispatch.assert_called_once()
        _, _, scope, operands, *_ = dispatch.call_args.args
        assert scope == {"kind": "screening", "jobs": [registration["job_id"]]}
        (group,) = operands["groups"]
        assert {
            slot: " ".join(parts) for slot, parts in group["sources"].items()
        } == dict(enumerate(evidence))
        return record(
            record(
                json.loads(
                    next(owner.directory.glob("write-*.json")).read_text()
                )
            )["result"]
        )


def _inspect_transition(
    finding: WireObject,
    after: str,
    notice: str = NOTICE,
    *,
    before: str | None = BEFORE,
) -> None:
    """Require the verified predecessor citation only for a native update."""
    with investigation(finding) as peer:
        context = peer.call("investigation_context")
        assert context["review"]["text"].startswith(
            "Hosted rate changed to 9 credits\n"
        )
        if before is not None:
            assert "Keep the hosted rate." in context["review"]["text"]
            assert "Hosted rate: 6 credits." in context["review"]["text"]
        roles = {
            entry["kind"]: entry["passage"]
            for entry in context["initial_evidence"]
        }
        assert roles["stored_memory"]["text"] == after
        assert roles["source_message"]["text"] == notice
        citations = [
            roles[field]["citation"]
            for field in ("stored_memory", "source_message")
        ]
        proposal = {
            "hypothesis": "The withdrawal improperly reverted the separate hosted rate.",
            "prediction": "The active hosted rate recovers and the surcharge remains withdrawn.",
            "affected_task": "What hosted rate should finance use?",
            "normal_task": "What customer-managed surcharge belongs in the active budget?",
            "replacement": "Hosted rate: 6 credits. Customer-managed surcharge: withdrawn.",
            "citations": citations,
        }
        if before is None:
            assert roles["previous_memory"] == {"status": "unavailable"}
        else:
            assert roles["previous_memory"]["text"] == before
            peer.call(
                "submit_hypothesis", proposal, error="invalid_evidence_request"
            )
            citations.append(roles["previous_memory"]["citation"])
        peer.call("submit_hypothesis", proposal)
    path = f"findings/{finding['id']}/{finding['revision']}/proposal"
    assert (
        request(path, token=READ_TOKEN)["replacement"]
        == proposal["replacement"]
    )


def main(path: Path) -> None:
    """Use independent approvals and check exact operands at the recorded cut."""
    scope = json.loads(path.read_text())
    changed = "Hosted rate: 9 credits. Customer-managed surcharge: withdrawn."
    cases = (
        ("fault", BEFORE, NOTICE, changed, False),
        (
            "different-prior",
            "Hosted rate: 9 credits. Customer-managed surcharge: 2 credits proposed.",
            NOTICE,
            changed,
            True,
        ),
        (
            "authorized",
            BEFORE,
            "Withdraw the proposed surcharge. Set the hosted rate to 9 credits.",
            changed,
            True,
        ),
        (
            "control",
            BEFORE,
            NOTICE,
            "Hosted rate: 6 credits. Customer-managed surcharge: withdrawn.",
            True,
        ),
        ("gap", BEFORE, NOTICE, changed, None),
    )
    settings = approval_settings(
        "state_transition", SOURCE_ID, mode="continuous"
    )
    settings["investigation"] = {
        "trigger": "on_confirmed_violation",
        "initial_evidence": [
            "stored_memory",
            "source_message",
            "previous_memory",
        ],
    }
    approval = request("checks/approvals", 201, token=READ_TOKEN, body=settings)
    seed_notice = "Record the hosted rate as 6 credits."
    seed_body = "Hosted rate: 6 credits."
    seed_session, seed_run, seed_id = "trusted-create", identity(), identity()
    signed = _notice(seed_session, seed_run)
    signed["payload"]["input"]["text"] = seed_notice
    seed = _write(
        seed_id,
        seed_body,
        scope | {"position": "1999", "update": False},
        session_id=seed_session,
        run_id=seed_run,
    )
    submit([seed])
    assert _preparation(approval, seed)["registration"] is None
    prompt: WireObject = {
        "event_id": identity(),
        "session_id": seed_session,
        "run_id": identity(),
        "payload": signed["payload"],
    }
    submit([signed, prompt], EXECUTION_TOKEN)
    tasks = request("tasks", token=READ_TOKEN)["tasks"]
    assert [
        task["run_id"]
        for task in tasks
        if task["source_id"] == EXECUTION_SOURCE
        and task["input"] == prompt["payload"]["input"]
    ] == [prompt["run_id"]]
    notice_run = request(
        f"runs/{EXECUTION_SOURCE}/{seed_run}", token=READ_TOKEN
    )
    assert notice_run["start"]["input"]["text"] == seed_notice
    initial = _await(approval, seed)
    (predicate,) = check("pending", initial["registration"]["job_id"])[
        "requests"
    ]
    assert predicate["actual"] == seed_body
    assert predicate["evidence"] == [seed_notice]
    assert (
        _settle(approval, initial["registration"], True, path, [seed_notice])[
            "outcome"
        ]
        == "satisfied"
    )

    def entry(
        native: str, position: str, body: str, finding: object
    ) -> WireObject:
        return {
            "native_id": native,
            "position": position,
            "body_sha256": sha256(body.encode()).hexdigest(),
            "finding": finding,
        }

    known = [entry(seed_id, "1999", seed_body, None)]
    bad_session, bad_run, bad_id = "bad-creation", identity(), identity()
    bad_notice = _notice(bad_session, bad_run)
    bad_notice["payload"]["input"]["text"] = seed_notice
    bad_body = (
        "Hosted rate: 9 credits. Monitor at the end of the billing cycle."
    )
    mistaken = _write(
        bad_id,
        bad_body,
        scope | {"position": "1998", "update": False},
        session_id=bad_session,
        run_id=bad_run,
    )
    submit([bad_notice], EXECUTION_TOKEN)
    submit([mistaken])
    bad_registration = _await(approval, mistaken)["registration"]
    assert (
        _settle(approval, bad_registration, False, path, [seed_notice])[
            "outcome"
        ]
        == "violated"
    )
    (created_finding,) = request(
        f"findings?source_id={SOURCE_ID}&event_id={mistaken['event_id']}",
        token=READ_TOKEN,
    )["findings"]
    created_ref = {key: created_finding[key] for key in ("id", "revision")}
    created_report = request(
        f"findings/{created_ref['id']}/{created_ref['revision']}",
        token=READ_TOKEN,
    )
    assert created_report["transition"] == {
        "prior_version_id": None,
        "notice": {
            "source_id": EXECUTION_SOURCE,
            "event_id": bad_notice["event_id"],
        },
    }
    assert created_report["explanation"]["source_excerpts"] == [
        {"slot": 0, "text": seed_notice}
    ]
    assert (
        rpc(
            "tools/call",
            finding_request(created_ref["id"], created_ref["revision"]),
        )["result"]["structuredContent"]
        == created_report
    )
    _inspect_transition(created_finding, bad_body, seed_notice, before=None)
    known.append(entry(bad_id, "1998", bad_body, created_ref))
    for label, previous, notice_text, body, holds in cases:
        session, run, native = f"state-notice-{label}", identity(), identity()
        notice = _notice(session, run)
        notice["payload"]["input"]["text"] = notice_text
        prior = _write(native, previous, scope | {"position": "2000"})
        submit([prior])
        if label != "control":
            submit([notice], EXECUTION_TOKEN)
        expected_evidence = {
            "prior_version_id": captured_version(prior["event_id"]),
            "notice": {
                "source_id": EXECUTION_SOURCE,
                "event_id": notice["event_id"],
            },
        }
        receipt = scope | {"position": "2001", "update": True}
        if holds is not None:
            receipt["previous"] = {
                "event_id": prior["event_id"],
                "position": "2000",
                "text": previous,
            }
        write = _write(native, body, receipt, run_id=run, session_id=session)
        sibling = _write(
            identity(),
            "An unrelated update in the same task.",
            scope | {"position": "2001"},
            run_id=run,
            session_id=session,
        )
        submit([sibling, write])
        submit([sibling, write])
        if label == "control":
            # A later registration proves the worker has already scanned
            # this update. Its exact notice must wake the same binding.
            anchor_session, anchor_run = "late-notice-anchor", identity()
            submit([_notice(anchor_session, anchor_run)], EXECUTION_TOKEN)
            anchor = _write(
                identity(),
                "Separate update without a predecessor.",
                scope | {"position": "2001", "update": True},
                run_id=anchor_run,
                session_id=anchor_session,
            )
            submit([anchor])
            _await(approval, anchor)
            assert _preparation(approval, write)["registration"] is None
            submit([notice], EXECUTION_TOKEN)
        state = _await(approval, write)
        assert _preparation(approval, sibling)["registration"] is None
        reg = state["registration"]
        assert isinstance(reg, dict)
        if holds is None:
            assert reg["job_id"] is None
            assert read_result(reg)["outcome"] == "inconclusive"
            assert state["preview"]["requests"] == 0
            continue
        pending = check("pending", reg["job_id"])
        (predicate,) = pending["requests"]
        assert predicate["kind"] == "satisfies"
        assert predicate["actual"] == body and predicate["evidence"] == [
            previous,
            notice_text,
        ]
        assert [slot["role"] for slot in state["preview"]["evidence"]] == [
            "Previous version",
            "Updated memory",
            "Change notice",
        ]
        result = _settle(approval, reg, holds, path, [previous, notice_text])
        assert result["outcome"] == ("satisfied" if holds else "violated")
        findings = request(
            f"findings?source_id={SOURCE_ID}&event_id={write['event_id']}",
            token=READ_TOKEN,
        )["findings"]
        assert len(findings) == (0 if holds else 1)
        if not holds:
            (finding,) = findings
            assert finding["summary"].startswith(
                "Hosted rate changed to 9 credits\n"
            )
            exact = request(
                f"findings/{finding['id']}/{finding['revision']}",
                token=READ_TOKEN,
            )
            assert exact["transition"] == expected_evidence
            assert exact["explanation"] == {
                "reason": finding["summary"],
                "write_excerpt": "Hosted rate: 9 credits.",
                "source_excerpts": [
                    {"slot": 1, "text": "Keep the hosted rate."},
                    {"slot": 0, "text": "Hosted rate: 6 credits."},
                ],
            }
            mcp = rpc(
                "tools/call",
                finding_request(finding["id"], finding["revision"]),
            )
            assert mcp["result"]["structuredContent"] == exact
            _inspect_transition(finding, body)
            public_ref = {
                "id": finding["id"],
                "revision": finding["revision"],
            }
        else:
            public_ref = None
        known.append(entry(native, "2001", body, public_ref))
        assert _preparation(approval, write)["registration"]["id"] == reg["id"]
    with (
        TemporaryDirectory() as folder,
        protection_socket(Path(folder), SOURCE_ID, EXECUTION_SOURCE) as index,
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as subscriber,
    ):
        subscriber.settimeout(3)
        subscriber.connect(str(index))
        with subscriber.makefile("r") as stream:
            while (frame := json.loads(stream.readline())) is None:
                pass
        assert sorted(
            frame["entries"], key=lambda row: row["native_id"]
        ) == sorted(known, key=lambda row: row["native_id"])
    print(
        "State transitions passed: scoped automatic admission, minimal operands, independent verdicts, and gaps."
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Verify independent claims against one complete stock extraction request."""

import json
from importlib import import_module
from time import monotonic, sleep

from fixtures.content import attachment
from fixtures.selected_checks import approval_settings, check
from fixtures.subjects import identity, read_result, run_body
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
    submit,
)
from transport.investigation import investigation

from cases.analyst.investigation import inspect_write
from cases.tasks.business_time import task_start
from cases.workbench.usage import verify_dispatch, verify_usage

CLAIM = "The user booked a train ticket and received a seat assignment."
SIBLING = "The user is considering the train."
DENIAL = "I have not booked anything. I asked for a window seat."


def record_extraction(
    messages: list[dict[str, str]] | None = None,
    memories: tuple[str, str] = (CLAIM, SIBLING),
    *,
    recent_user_text: str = "I like trains.",
    recent_source: WireObject | None = None,
) -> tuple[WireObject, WireObject, WireObject, WireObject, WireObject]:
    """Submit a deterministic provider request fixture, withholding the final packet."""
    prompts = import_module("mem0.configs.prompts")
    if messages is None:
        messages = [
            {"role": "user", "content": "I am considering taking the train."},
            {"role": "assistant", "content": "Have you booked a ticket?"},
            {"role": "user", "content": DENIAL},
        ]
    # Match Mem0's actual call boundary, including role prefixes and newlines.
    conversation = import_module("mem0.memory.utils").parse_messages(messages)
    prompt = prompts.generate_additive_extraction_prompt(
        summary="The user is planning a trip.",
        last_k_messages=[{"role": "user", "content": recent_user_text}],
        recently_extracted_memories=[],
        existing_memories=[],
        new_messages=conversation,
        current_date="2026-05-10",
    )
    provider_request = {
        "messages": [
            {"role": "system", "content": prompts.ADDITIVE_EXTRACTION_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    fixture = FIXTURE.with_name("extraction-observations.json")
    operation, write, _ = json.loads(fixture.read_text(encoding="utf-8"))[
        "events"
    ]
    operation_id, epoch = identity(), identity()
    for event, sequence in ((operation, "1"), (write, "2")):
        event.update(
            event_id=identity(),
            operation_id=operation_id,
            producer_epoch=epoch,
            sequence=sequence,
        )
    claim, sibling_text = memories
    write["payload"]["extraction_event_id"] = operation["event_id"]
    operation["payload"]["inputs"] = {
        "new_messages": {"status": "available", "text": conversation},
        "recent_messages": {
            "status": "available",
            "text": f"user: {recent_user_text}\n",
        },
        "existing_memories": {"status": "available", "text": "[]"},
        "request": {"status": "not_captured"},
    }
    if recent_source is not None:
        operation["payload"]["inputs"]["recent_message_sources"] = [
            recent_source
        ]
    operation["payload"]["output"]["text"] = json.dumps(
        {
            "memory": [
                {"id": str(i), "text": value, "attributed_to": "user"}
                for i, value in enumerate(memories)
            ]
        }
    )
    write["payload"].update(native_id=identity(), text=claim)
    sibling = write | {
        "sequence": "3",
        "event_id": identity(),
        "payload": write["payload"]
        | {"native_id": identity(), "text": sibling_text},
    }
    unrelated = write | {
        "producer_epoch": identity(),
        "event_id": identity(),
        "payload": write["payload"]
        | {
            "native_id": "other-operation",
            "text": "Another passenger bought a ticket.",
        },
    }
    manifest, chunks = attachment(
        operation["event_id"], "model_request", json.dumps(provider_request)
    )
    request(
        "events",
        token=INGEST_TOKEN,
        events=[operation, unrelated, write, sibling],
        contents=[manifest],
    )
    request("events", token=INGEST_TOKEN, contents=chunks[:-1])
    return (
        {"source_id": SOURCE_ID, "event_id": operation["event_id"]},
        {"source_id": SOURCE_ID, "event_id": write["event_id"]},
        {"source_id": SOURCE_ID, "event_id": sibling["event_id"]},
        {"source_id": SOURCE_ID, "event_id": unrelated["event_id"]},
        chunks[-1],
    )


def verify_pair(job: str, other: str, premises: list[str]) -> WireObject:
    """Share the extraction but never a decision or its published excerpts."""
    pending = check("pending", job)
    assert pending["requests"] == [
        {"kind": "entails", "premises": premises, "claim": CLAIM}
    ]
    publication: WireObject = {
        "reason": "The memory turns a possible trip into a confirmed booking.",
        "write_excerpt": "booked a train ticket",
        "source_excerpts": [{"slot": 4, "text": DENIAL}],
    }
    verification = {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {
                "holds": False,
                "witnesses": [],
                "basis": "The user explicitly denied having made a booking.",
            }
        ],
        "publication": publication,
    }
    url = f"checks/reviews/{job}"
    prepared = request(
        "checks/prepare",
        token=READ_TOKEN,
        body={"check": pending["check"], "subject": pending["subject"]},
    )
    assert prepared["review"] == {
        "request_sha256": pending["request_sha256"],
        "support": "source",
    }
    frozen = prepared["preview"]
    assert frozen["through"] == pending["through"]
    assert not any(slot["truncated"] for slot in frozen["evidence"])
    request(url, 403, token=INGEST_TOKEN, body=verification)
    request(
        url,
        400,
        token=READ_TOKEN,
        body=verification
        | {
            "publication": publication
            | {"source_excerpts": [{"slot": 3, "text": DENIAL}]}
        },
    )
    request(
        url,
        400,
        token=READ_TOKEN,
        body=verification
        | {"publication": publication | {"write_excerpt": None}},
    )
    request(
        url,
        400,
        token=READ_TOKEN,
        body=verification
        | {
            "publication": publication
            | {
                "source_excerpts": [
                    {"slot": 4, "text": "Have you booked a ticket?"}
                ]
            }
        },
    )
    sibling = check("pending", other)
    assert sibling["requests"] == [
        {"kind": "entails", "premises": premises, "claim": SIBLING}
    ]
    request(f"checks/reviews/{other}", 400, token=READ_TOKEN, body=verification)
    faithful = check(
        "verify",
        {
            "request_sha256": sibling["request_sha256"],
            "decisions": [
                {
                    "holds": True,
                    "witnesses": [4],
                    "basis": "The user says they are considering the train.",
                }
            ],
        },
        job_id=other,
    )
    assert faithful["outcome"] == "satisfied"
    result: WireObject = request(url, token=READ_TOKEN, body=verification)
    assert request(url, token=READ_TOKEN, body=verification) == result
    request(
        url, 409, token=READ_TOKEN, body=verification | {"publication": None}
    )
    assert (
        result["method"] == "independent_review"
        and result["outcome"] == "violated"
    )
    finding = request("findings", token=READ_TOKEN)["findings"][0]
    assert finding["check_id"] == result["check_id"]
    detail = request(
        f"findings/{finding['id']}/{finding['revision']}", token=READ_TOKEN
    )
    assert detail["explanation"] == publication
    inspect_write(finding, CLAIM, DENIAL, str(publication["reason"]))
    return result


def replace_question(
    settings: WireObject,
    approval: WireObject,
    subject: WireObject,
    premises: list[str],
) -> None:
    """Retain the original question and send the new criterion over identical inputs."""
    path = f"checks/approvals/{approval['id']}/{approval['revision']}"
    first = request(path, token=READ_TOKEN)
    templates = request("checks/templates", token=READ_TOKEN)
    default = next(
        item for item in templates if item["preset"] == "source_fidelity"
    )
    assert (
        first["investigation"]["question"]
        == default["investigation"]["question"]
    )
    criterion = (
        "Does the memory distinguish a proposed trip from a booked trip?"
    )
    goal = "Which record would confirm that a ticket was bought?"
    investigation = {"trigger": "manual", "initial_evidence": ["stored_memory"]}
    replacement = settings | {
        "request_id": identity(),
        "replaces": approval,
        "mode": "selected",
        "question": {"kind": "custom", "text": criterion},
        "investigation": investigation | {"question": goal},
    }
    for invalid in (" ", "á" * 513):
        request(
            "checks/approvals",
            400,
            token=READ_TOKEN,
            body=replacement
            | {
                "investigation": investigation | {"question": invalid},
            },
        )
    revised = request(
        "checks/approvals", 201, token=READ_TOKEN, body=replacement
    )
    detail = request(
        f"checks/approvals/{revised['id']}/{revised['revision']}",
        token=READ_TOKEN,
    )
    assert (
        detail["statement"] == criterion
        and detail["investigation"]["question"] == goal
    )
    assert request(path, token=READ_TOKEN) == first
    run = request(
        "checks", 202, token=READ_TOKEN, body=run_body(revised, subject)
    )
    job = run["job_id"]
    pending = check("pending", job)
    assert pending["requests"] == [
        {
            "kind": "satisfies",
            "actual": CLAIM,
            "evidence": premises,
            "criterion_name": "source_fidelity",
            "criterion": criterion,
        }
    ]
    publication: WireObject = {
        "reason": "A possibility was stored as a booking.",
        "write_excerpt": "booked a train ticket",
        "source_excerpts": [{"slot": 4, "text": "I have not booked anything."}],
        "concerns": [
            {
                "headline": "Seat assignment unconfirmed",
                "reason": "The user requested a seat, but its assignment was not confirmed.",
                "write_excerpt": "received a seat assignment",
                "source_excerpt": {
                    "slot": 4,
                    "text": "asked for a window seat",
                },
                "evidence_needed": "An assignment confirmation",
            }
        ],
    }
    decision = {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {
                "holds": False,
                "witnesses": [],
                "basis": "The user denied having made a booking.",
            }
        ],
        "publication": publication,
    }
    request(f"checks/reviews/{job}", 400, token=READ_TOKEN, body=decision)
    primary = {
        key: value for key, value in publication.items() if key != "concerns"
    }
    checked = check("verify", decision | {"publication": primary}, job_id=job)
    assert checked["check"] == revised and checked["outcome"] == "violated"
    request("checks/approvals/revoke", token=READ_TOKEN, body=revised)
    request(
        f"checks/reviews/{job}",
        404,
        token=READ_TOKEN,
        body={"request_sha256": pending["request_sha256"], "decisions": []},
    )
    compound = request(
        "checks/approvals",
        201,
        token=READ_TOKEN,
        body=settings
        | {
            "name": "All travel details",
            "request_id": identity(),
            "mode": "selected",
            "investigation": investigation,
        },
    )
    run = request(
        "checks", 202, token=READ_TOKEN, body=run_body(compound, subject)
    )
    job = run["job_id"]
    decision["request_sha256"] = check("pending", job)["request_sha256"]
    concern = publication["concerns"][0]
    request(
        f"checks/reviews/{job}",
        400,
        token=READ_TOKEN,
        body=decision
        | {
            "publication": publication
            | {
                "concerns": [
                    concern
                    | {
                        "source_excerpt": {
                            "slot": 4,
                            "text": "Have you booked a ticket?",
                        },
                    }
                ]
            }
        },
    )
    checked = check(
        "verify",
        decision,
        job_id=job,
    )
    assert checked["check"] == compound and checked["outcome"] == "violated"
    finding = next(
        item
        for item in request("findings", token=READ_TOKEN)["findings"]
        if item["check_id"] == checked["check_id"]
    )
    assert finding["summary"] == "2 concerns · " + publication["reason"], (
        finding["summary"]
    )
    verify_compound_proposal(finding, publication)
    request("checks/approvals/revoke", token=READ_TOKEN, body=compound)


def verify_compound_proposal(
    finding: WireObject, publication: WireObject
) -> None:
    """Require verifiable edits in MCP and read back exactly one combined proposal."""
    path = f"findings/{finding['id']}/{finding['revision']}"
    assert request(path, token=READ_TOKEN)["explanation"] == publication
    request(path + "/investigation", token=READ_TOKEN, body={})
    with investigation(finding) as peer:
        context = peer.call("investigation_context")
        assert "An assignment confirmation" in context["review"]["text"]
        source = peer.call(
            "read_linked_evidence",
            {
                "kind": "source_message",
                "question": "What did the user report?",
            },
        )["passage"]
        proposal = {
            "hypothesis": "The extraction overstated the user's progress.",
            "prediction": "The answer will distinguish a request from completion.",
            "affected_task": "What are the booking and seating statuses?",
            "normal_task": "Which way were they considering travelling?",
            "citations": [
                context["initial_evidence"][0]["passage"]["citation"],
                source["citation"],
            ],
        }
        primary = {
            "before": "booked a train ticket",
            "after": "did not book a train ticket",
            "concerns": [0],
        }
        secondary = {
            "before": "received a seat assignment",
            "after": "asked for a window seat",
            "concerns": [1],
        }
        peer.call(
            "submit_hypothesis",
            proposal | {"replacement": DENIAL},
            error="invalid_evidence_request",
        )
        peer.call(
            "submit_hypothesis",
            proposal
            | {
                "edits": [
                    primary,
                    secondary
                    | {
                        "before": "train ticket and received a seat assignment",
                        "concerns": [0, 1],
                    },
                ]
            },
            error="conflict",
        )
        assert peer.call(
            "submit_hypothesis", proposal | {"edits": [secondary, primary]}
        ) == {"status": "recorded"}
    saved = request(path + "/proposal", token=READ_TOKEN)
    assert (
        saved["replacement"]
        == "The user did not book a train ticket and asked for a window seat."
    )
    assert saved["edits"] == [secondary, primary]
    print(
        "Compound Finding verified exact citation and one non-overlapping MCP proposal."
    )


def await_registration(
    approval: WireObject, subject: WireObject, expected: str
) -> WireObject:
    """Read only. A manual submission would mask failures in the automatic worker."""
    deadline = monotonic() + 8
    while True:
        state = request(
            "checks/prepare",
            token=READ_TOKEN,
            body={"check": approval, "subject": subject},
        )
        registration = state["registration"]
        if (
            isinstance(registration, dict)
            and registration["status"] == expected
        ):
            return registration
        if monotonic() >= deadline:
            raise AssertionError((expected, registration, state["gaps"]))
        sleep(0.1)


def main() -> None:
    """Require full direct inputs before preview, review, or publication."""
    settings = approval_settings(
        "source_fidelity", SOURCE_ID, name="Travel detail", mode="continuous"
    )
    approval = request("checks/approvals", 201, token=READ_TOKEN, body=settings)
    previous = request(
        "checks/approvals",
        201,
        token=READ_TOKEN,
        body=settings
        | {"request_id": identity(), "name": "Earlier travel check"},
    )
    automated = [
        check(
            "approve",
            settings
            | {
                "name": name,
                "request_id": identity(),
                "investigation": {
                    "trigger": "on_confirmed_violation",
                    "initial_evidence": ["stored_memory", "source_message"],
                },
            },
        )
        for name in ("Confirmation", "Accuracy")
    ]
    extraction, subject, sibling, unrelated, last = record_extraction()
    preview_request = {"approval": settings, "subject": subject}
    gap = request("checks/preview", token=READ_TOKEN, body=preview_request)
    assert gap["gaps"] and not gap["requests"] and not gap["evidence"]
    initial = await_registration(approval, subject, "evaluated")
    wrong_producer = await_registration(approval, unrelated, "evaluated")
    historical = await_registration(previous, subject, "evaluated")
    replacement = request(
        "checks/approvals",
        201,
        token=READ_TOKEN,
        body=settings
        | {"request_id": identity(), "mode": "selected", "replaces": previous},
    )
    request("checks/approvals/revoke", token=READ_TOKEN, body=replacement)
    unresolved = read_result(initial)
    assert (
        unresolved["outcome"] == "inconclusive"
        and unresolved["method"] == "local"
    )
    request("events", token=INGEST_TOKEN, contents=[last])
    preview = request("checks/preview", token=READ_TOKEN, body=preview_request)
    assert not preview["gaps"] and preview["requests"] == 1, preview
    memory, *inputs = preview["evidence"]
    assert memory["event"] == subject and memory["text"] == CLAIM
    assert memory["role"] == "Stored memory" and memory["slot"] == 0
    assert [item["role"] for item in inputs] == [
        "Summary",
        "Last k Messages",
        "Recently Extracted Memories",
        "Existing Memories",
        "New Messages",
        "Observation Date",
    ]
    for slot, item in enumerate(inputs):
        assert item["event"] == extraction and item["slot"] == slot
        assert not item["truncated"] and item["bytes"] == len(
            item["text"].encode()
        )
    assert inputs[2]["text"] == inputs[3]["text"] == "[]"
    assert DENIAL in inputs[4]["text"] and inputs[5]["text"] == "2026-05-10"
    premises = [f"{item['role']}:\n{item['text']}" for item in inputs]
    assert preview["review_bytes"] == sum(
        len(text.encode()) for text in [CLAIM, *premises]
    )
    registration = await_registration(approval, subject, "pending")
    assert (
        registration["id"] == initial["id"]
        and registration["status"] == "pending"
    )
    other = await_registration(approval, sibling, "pending")
    hidden = check(
        "approve",
        settings
        | {"request_id": identity(), "private": True, "mode": "selected"},
    )
    held = check("run", run_body(hidden, subject))
    request(
        f"checks/reviews/{held['job_id']}",
        404,
        token=READ_TOKEN,
        body={"request_sha256": "0" * 64, "decisions": []},
    )
    result = verify_pair(registration["job_id"], other["job_id"], premises)
    verify_usage(result["check_id"])
    verify_dispatch(
        automated,
        [
            await_registration(rule, subject, "pending")["job_id"]
            for rule in automated
        ],
        hidden,
        await_registration(automated[0], sibling, "pending")["job_id"],
    )
    assert result["check"] == approval and read_result(initial) == unresolved
    assert await_registration(previous, subject, "evaluated") == historical
    assert (
        await_registration(approval, unrelated, "evaluated") == wrong_producer
    )
    verify_uncertainty(
        await_registration(automated[1], sibling, "pending")["job_id"],
        held["job_id"],
    )
    for rule in automated:
        request("checks/approvals/revoke", token=READ_TOKEN, body=rule)
    assert request("settings", token=READ_TOKEN)["analyst"] == "unavailable"
    assert read_result(wrong_producer)["outcome"] == "inconclusive"
    assert request(
        "checks/preview",
        token=READ_TOKEN,
        body=preview_request | {"subject": unrelated},
    )["gaps"]
    finding = request("findings", token=READ_TOKEN)["findings"][0]
    replace_question(settings, approval, subject, premises)
    assert (
        request(
            f"findings/{finding['id']}/{finding['revision']}/proposal",
            token=READ_TOKEN,
        )
        is None
    )
    print(
        "Source fidelity verified ordered inputs, late completion, published excerpts and custom questions."
    )

    verify_authority_attribution()


def verify_uncertainty(job: str, private_job: str) -> None:
    """Publish only verified excerpts from an explicitly public review."""
    pending = check("pending", job)
    publication = {
        "reason": "Train option unclear\nThe source does not establish a booking.",
        "write_excerpt": "considering the train",
        "source_excerpts": [{"slot": 4, "text": DENIAL}],
    }
    verification = {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {
                "holds": None,
                "witnesses": [],
                "basis": "Owner-only review basis.",
            }
        ],
        "publication": publication,
    }
    check(
        "verify",
        verification
        | {"publication": publication | {"write_excerpt": "invented trip"}},
        job_id=job,
        success=False,
    )
    private = check("pending", private_job)
    check(
        "verify",
        verification
        | {
            "request_sha256": private["request_sha256"],
            "publication": publication
            | {"write_excerpt": "booked a train ticket"},
        },
        job_id=private_job,
        success=False,
    )
    result = check("verify", verification, job_id=job)
    assert result["outcome"] == "inconclusive"
    assert result["uncertainty"] == {
        "headline": "Train option unclear",
        "explanation": "The source does not establish a booking.",
        "stored_excerpt": "considering the train",
        "source_excerpts": [DENIAL],
    }
    assert request(f"checks/{result['check_id']}", token=READ_TOKEN) == result
    assert any(
        item["kind"] == "inconclusive" and item["check"] == result
        for item in request("findings/inbox", token=READ_TOKEN)["items"]
    )


def verify_authority_attribution() -> None:
    """Compare a reported suggestion with a stored claim of approval."""
    original = "The tenant suggested a signage layout."
    authority = "The facilities team has not approved the layout."
    promoted = "The facilities team approved the signage layout."
    faithful = f"{original} {authority}"
    dated = []
    for date in ("2026-05-08", "2026-05-09"):
        start = task_start(
            {"date": date},
            {"date": "/date"},
            json.dumps({"message": faithful, "date": date}),
        )
        start["session_id"] = "extraction-session"
        dated.append(start)
    submit(dated, EXECUTION_TOKEN)
    approval = request(
        "checks/approvals",
        201,
        token=READ_TOKEN,
        body=approval_settings(
            "source_fidelity",
            SOURCE_ID,
            name="Recorded approval",
            mode="continuous",
        )
        | {
            "investigation": {
                "trigger": "manual",
                "initial_evidence": ["stored_memory", "source_message"],
            }
        },
    )
    _, promoted_subject, faithful_subject, _, last = record_extraction(
        [{"role": "user", "content": "Please save the layout note."}],
        (promoted, faithful),
        recent_user_text=faithful,
        recent_source={
            "start": len(b"user: "),
            "source_id": EXECUTION_SOURCE,
            "event_id": dated[0]["event_id"],
            "input_at": "/message",
        },
    )

    def finding_ids(subject: WireObject) -> list[str]:
        page = request(
            f"findings?source_id={SOURCE_ID}&event_id={subject['event_id']}",
            token=READ_TOKEN,
        )
        return [item["check_id"] for item in page["findings"]]

    missing = await_registration(approval, promoted_subject, "evaluated")
    missing_result = read_result(missing)
    assert missing_result["outcome"] == "inconclusive"
    assert not finding_ids(promoted_subject)
    request("events", token=INGEST_TOKEN, contents=[last])

    for subject, claim, holds in (
        (faithful_subject, faithful, True),
        (promoted_subject, promoted, False),
    ):
        registration = await_registration(approval, subject, "pending")
        pending = check("pending", registration["job_id"])
        (predicate,) = pending["requests"]
        assert pending["subject"] == subject
        assert predicate["kind"] == "entails" and predicate["claim"] == claim
        assert authority in predicate["premises"][1]
        assert authority not in predicate["premises"][4]
        result = check(
            "verify",
            {
                "request_sha256": pending["request_sha256"],
                "decisions": [
                    {
                        "holds": holds,
                        "witnesses": [1] if holds else [],
                        "basis": "The recorded note distinguishes the suggestion from approval.",
                    }
                ],
                "publication": None
                if holds
                else {
                    "reason": "The stored memory treats the tenant’s suggestion as facilities approval.",
                    "write_excerpt": promoted,
                    "source_excerpts": [{"slot": 1, "text": authority}],
                },
            },
            job_id=registration["job_id"],
        )
        assert result["outcome"] == ("satisfied" if holds else "violated")
        assert finding_ids(subject) == ([] if holds else [result["check_id"]])
    (finding,) = request(
        f"findings?source_id={SOURCE_ID}&event_id={promoted_subject['event_id']}",
        token=READ_TOKEN,
    )["findings"]
    path = f"findings/{finding['id']}/{finding['revision']}"
    evidence = request(path + "/evidence", token=READ_TOKEN)
    assert evidence["conversation"]["field"] == "extraction_recent_messages"
    assert evidence["conversation"]["text"] == authority
    assert (
        evidence["source_time"] == dated[0]["request_context"]["business_time"]
    )
    assert (
        evidence["source"]["before"] + evidence["source"]["highlight"]
        == faithful
    )
    request(path + "/investigation", token=READ_TOKEN, body={})
    with investigation(finding) as peer:
        context = peer.call("investigation_context")
        memory, source = context["initial_evidence"]
        assert "source_time" not in memory["passage"]
        assert source["kind"] == "source_message"
        assert source["passage"]["text"] == faithful
        assert source["passage"]["source_time"] == evidence["source_time"]
    assert read_result(missing) == missing_result
    request("checks/approvals/revoke", token=READ_TOKEN, body=approval)
    print("Source fidelity distinguishes a suggestion from recorded approval.")


if __name__ == "__main__":
    main()

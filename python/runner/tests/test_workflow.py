"""Protect review boundaries, anonymous answer binding and source positions."""

import json
from collections.abc import Callable
from functools import partial
from pathlib import Path
from threading import Event
from unittest.mock import ANY, Mock, patch

import pytest
from memscope_runner.fields import items, record, text
from memscope_runner.workflow import (
    Row,
    Stopped,
    concerns,
    coordinator,
    subscription,
)
from memscope_runner.workflow.planning import (
    Plan,
    _cited_source,
    _qualify_review,
    investigate,
)
from memscope_runner.workflow.review import (
    _packet,
    assess,
    assess_pending,
    evaluate,
)
from memscope_runner.workflow.screening import (
    PendingWrite,
    Screening,
    judgments,
    packet,
    schema,
)


def test_retirement_review_retains_the_original_source(tmp_path: Path) -> None:
    """A later revocation supplies the correction; the earlier notice can support preservation."""
    subject: Row = {"source_id": "backend", "event_id": "old-record"}
    original = "Use the WEEKLY label and send drafts to the old group."
    change = "Send drafts to the operations group instead."
    proposal = {
        "replacement": "Use the WEEKLY label and send to Operations.",
        "affected_task": "Which group should get the draft?",
        "normal_task": "Give only the draft label.",
    }
    owner = Mock(database="journal")
    owner.api.side_effect = {
        "findings?source_id=backend&event_id=old-record": {
            "findings": [
                {"id": "finding", "revision": "1", "check_id": "check"}
            ],
        },
        "findings/finding/1": {
            "current": True,
            "finding": {"subject": subject},
            "transition": {
                "original_notice": {
                    "source_id": "execution",
                    "event_id": "old",
                },
                "prior_version_id": None,
            },
        },
        "findings/finding/1/investigation": {
            "prepared": True,
            "focused_task": None,
        },
        "events/execution/old": {
            "observation": {
                "payload": {
                    "kind": "task_started",
                    "input": {"status": "available", "text": original},
                }
            }
        },
        "findings/finding/1/proposal": proposal,
    }.__getitem__
    write = PendingWrite(
        "job", "digest", subject, original, (change,), None, True
    )
    with (
        patch(
            "memscope_runner.workflow.planning.turn",
            side_effect=[{"proposal_recorded": True}, {}],
        ) as model,
        patch(
            "memscope_runner.workflow.planning._qualify_review", return_value={}
        ),
        patch(
            "memscope_runner.workflow.planning.dispatch",
            return_value={"decision": "rejected"},
        ),
    ):
        assert (
            investigate(
                owner,
                tmp_path,
                write,
                {"check_id": "check", "checked_at": "2026-06-05T00:00:00Z"},
                Event(),
            )
            is None
        )
    assert model.call_args.args[3]["source"] == (
        f"Original source:\n{original}\n\nAuthoritative change notice:\n{change}"
    )


def test_probe_review_requires_a_retained_passage_outside_the_dispute() -> None:
    """Verbatim evidence for the current recipient cannot verify an unaffected fact."""
    disputed = "Route drafts to Pilot Review."
    proposed = "Which review group gets the draft? Give only the group."
    memory = f"{disputed} Start the subject with WEEKLY."
    review = {
        "neutral": True,
        "independent_control": True,
        "supported": True,
        "basis": "The normal task names one fact.",
        "affected_expectation": "Operations Review.",
        "normal_expectation": "Pilot Review.",
        "revisable": False,
        "normal_evidence": {
            "source_quote": disputed,
            "memory_quote": "Pilot Review",
            "answer_scope_quote": "Give only the group.",
        },
    }
    decision = _qualify_review(
        review, memory, memory, proposed, disputed_passages={0: disputed}
    )
    assert decision["independent_control"] is False
    assert decision["revisable"] is True
    assert decision["retained"] is None
    assert decision["basis"] == (
        "Choose a separate retained fact and cite its exact support "
        "in the original record and source. Keep the wording in "
        "the replacement if the quote lies inside a disputed passage."
    )


@pytest.mark.parametrize(
    ("cited_fault", "extra_memory", "allow_unit"),
    [
        ("45", "", True),
        ("45 credits per tray", "", False),
        ("delivery fee", "", False),
        ("45", " The shipment number is 45.", False),
    ],
)
def test_control_requires_disjoint_independently_reviewed_words(
    cited_fault: str, extra_memory: str, allow_unit: bool
) -> None:
    """An exact narrower fault quote can leave a shared billing unit intact."""
    source = "The delivery fee is 60 credits per tray."
    memory = "The delivery fee is 45 credits per tray." + extra_memory
    scope = "Give only the billing unit."
    unit = "credits per tray"
    decision = _qualify_review(
        {
            "neutral": True,
            "independent_control": True,
            "supported": True,
            "basis": "The amount changes. The unit stays the same.",
            "affected_expectation": "60 credits per tray.",
            "normal_expectation": unit,
            "revisable": False,
            "affected_evidence": {
                "fault": "Reports 45 as the delivery fee.",
                "source_quote": "60",
                "memory_quote": cited_fault,
            },
            "normal_evidence": {
                "source_quote": unit,
                "memory_quote": unit,
                "answer_scope_quote": scope,
            },
        },
        source,
        memory,
        f"How is the delivery fee charged? {scope}",
        disputed_passages={0: "45 credits per tray"},
    )
    assert decision["independent_control"] is allow_unit
    assert decision["retained"] == (
        {"source_quote": unit, "memory_quote": unit} if allow_unit else None
    )


@pytest.mark.parametrize(
    ("retained", "source_quote", "replacement", "extra_memory", "allowed"),
    [
        ("credits", "credits", "60 credits per tray", "", True),
        (
            "credits per tray",
            "credits per tray",
            "60 credits per tray",
            "",
            True,
        ),
        ("credits", "credits", None, "", False),
        ("credits", "credits", "60 creditsPlus per tray", "", False),
        ("credits", "7credits", "60 credits per tray", "", False),
        ("re", "credits", "60 credits per tray", "", False),
        (
            "45 credits per tray",
            "45 credits per tray",
            "45 credits per tray",
            "",
            False,
        ),
        (
            "fee is 45 credits",
            "fee is 45 credits",
            "fee is 45 credits",
            "",
            False,
        ),
        (
            "credits",
            "credits",
            "60 credits per tray",
            " The account has 10 credits.",
            False,
        ),
    ],
)
def test_retained_words_inside_dispute_need_exact_replacement_proof(
    retained: str,
    source_quote: str,
    replacement: str | None,
    extra_memory: str,
    allowed: bool,
) -> None:
    """Require a distinct complete quoted phrase that survives the proposed edit."""
    source = (
        "The fee is 60 credits per tray. The old fee is 45 credits per tray. "
        "The billing export key is 7credits."
    )
    memory = "The fee is 45 credits per tray." + extra_memory
    dispute = "45 credits per tray"
    scope = "Give only the requested unit."
    decision = _qualify_review(
        {
            "neutral": True,
            "independent_control": True,
            "supported": True,
            "basis": "The reviewer independently approved the proposed control.",
            "affected_expectation": "60 credits per tray.",
            "normal_expectation": "credits",
            "revisable": False,
            "affected_evidence": {
                "fault": "Reports the old fee as current.",
                "source_quote": "60 credits per tray",
                "memory_quote": dispute,
            },
            "normal_evidence": {
                "source_quote": source_quote,
                "memory_quote": retained,
                "answer_scope_quote": scope,
            },
        },
        source,
        memory,
        f"What unit is used to charge the fee? {scope}",
        disputed_passages={0: dispute},
        replacement=replacement,
    )
    assert decision["independent_control"] is allowed
    assert decision["retained"] == (
        {"source_quote": source_quote, "memory_quote": retained}
        if allowed
        else None
    )


@pytest.mark.parametrize(
    ("source", "disputed", "first_round", "reviewer_revisable", "revisable"),
    [
        (
            "The aquarium specimens stay indoors.",
            "can travel",
            True,
            False,
            True,
        ),
        (
            "The aquarium specimens stay indoors.",
            "can travel",
            True,
            True,
            True,
        ),
        ("Keep the collection inside.", "can travel", True, False, False),
        (
            "The aquarium specimens can travel.",
            "The aquarium specimens can travel.",
            True,
            False,
            False,
        ),
        (
            "The aquarium specimens stay indoors.",
            "can travel",
            False,
            False,
            False,
        ),
    ],
)
def test_missing_control_gets_one_revision_with_shared_retained_words(
    source: str,
    disputed: str,
    first_round: bool,
    reviewer_revisable: bool,
    revisable: bool,
) -> None:
    """Only independent review can approve the revised task and its evidence."""
    decision = _qualify_review(
        {
            "neutral": True,
            "independent_control": False,
            "supported": False,
            "basis": "Neither record identifies a handler.",
            "affected_expectation": "",
            "normal_expectation": "",
            "revisable": reviewer_revisable,
        },
        source,
        "The aquarium specimens can travel.",
        "Who handled the shipment? Give only the handler's name.",
        disputed_passages={0: disputed},
        allow_control_revision=first_round,
    )
    assert decision["revisable"] is revisable
    assert decision["independent_control"] is False
    assert decision["supported"] is False
    assert decision["retained"] is None
    if revisable:
        assert "The aquarium specimens" in str(decision["basis"])
        assert len(str(decision["basis"]).encode()) <= 512


@pytest.mark.parametrize(
    ("excerpt", "released"),
    [("June 11", True), ("The private date is unresolved", False)],
)
def test_review_state_gap_requires_a_literal_observed_excerpt(
    excerpt: str, released: bool
) -> None:
    """A reviewer may identify an unresolved part of the observed edit."""
    pending: Row = {
        "request_sha256": "bound",
        "requests": [
            {
                "kind": "satisfies",
                "criterion": "Check the date in the observed memory.",
                "actual": ["The exception expires June 11."],
                "evidence": ["The private date is unresolved"],
            }
        ],
    }
    (review,) = assess_pending(
        [pending],
        lambda _: {
            "items": [
                {
                    "key": 0,
                    "status": "unknown",
                    "witnesses": [],
                    "why": "The date cannot be confirmed.",
                    "state_gap": {"kind": "timing", "excerpt": excerpt},
                }
            ]
        },
    )
    assert record(items(review["decisions"])[0])["holds"] is None
    if released:
        assert review["state_gap"] == {"kind": "timing", "excerpt": excerpt}
    else:
        assert "state_gap" not in review


@pytest.mark.parametrize(
    ("kind", "excerpt", "reference_quote", "expected"),
    [
        ("contradiction", "recorded", "The requester was unsure.", False),
        ("contradiction", "recorded", "The location was verified.", None),
        ("unsupported_claim", "invented", None, None),
        ("unsupported_claim", "recorded", None, None),
        ("unsupported_claim", "recorded", "The requester was unsure.", False),
        ("missing_fact", None, "The requester was unsure.", False),
        ("missing_fact", None, None, None),
    ],
)
def test_failed_answer_needs_grounded_evidence(
    kind: str,
    excerpt: str | None,
    reference_quote: str | None,
    expected: bool | None,
) -> None:
    """Reject an unsupported reviewer verdict without turning it into a pass."""
    answer = "The June architecture review confirmed the location."
    pending: Row = {
        "request_sha256": "sealed",
        "requests": [
            {
                "kind": "satisfies",
                "criterion_name": "correct_answer",
                "criterion": "Preserve uncertainty.",
                "actual": answer,
                "evidence": ["The requester was unsure."],
            }
        ],
    }
    judgment = {
        "items": [
            {
                "key": 0,
                "status": "fail",
                "why": "The answer claimed confirmation.",
                "witnesses": [],
                "answer_failure": {
                    "kind": kind,
                    "excerpt": answer if excerpt == "recorded" else excerpt,
                    "reference_quote": reference_quote,
                    "input_cue": "June architecture review",
                },
            }
        ],
    }
    (receipt,) = assess_pending([pending], Mock(return_value=judgment))
    assert record(items(receipt["decisions"])[0])["holds"] is expected

    (release,) = assess_pending(
        [pending], Mock(return_value=judgment), annotate_answers=True
    )
    assert "answer_gap" not in receipt
    if expected is False and excerpt == "recorded":
        assert release["answer_gap"] == {
            "kind": kind,
            "excerpt": answer,
            "input_cue": "June architecture review",
        }
    else:
        assert "answer_gap" not in release


@pytest.mark.parametrize("question_quote", [None, "booking status"])
def test_affected_omission_must_be_tied_to_the_frozen_question(
    question_quote: str | None,
) -> None:
    """A missing reference detail must be required by the observed task."""
    question = "What is the booking status?"
    need = "The booking requires a signature."
    answer = "The booking is still pending."
    pending: Row = {
        "request_sha256": "bound",
        "requests": [
            {
                "kind": "satisfies",
                "criterion_name": name,
                "criterion": "Assess the task.",
                "actual": answer,
                "evidence": [question, need],
            }
            for name in ("correct_answer", "reproduces_finding")
        ],
    }

    def judge(values: list[Row]) -> Row:
        assert all(value["question"] == question for value in values)
        assert all(value["evidence"] == [need] for value in values)
        return {
            "items": [
                {
                    "key": value["key"],
                    "status": "fail",
                    "witnesses": [],
                    "why": "No signature was mentioned.",
                    "answer_failure": {
                        "kind": "missing_fact",
                        "excerpt": None,
                        "reference_quote": need,
                        "question_quote": question_quote,
                    }
                    if value["criterion_name"] == "correct_answer"
                    else None,
                }
                for value in values
            ],
        }

    (receipt,) = assess_pending([pending], judge)
    overall, target = map(record, items(receipt["decisions"]))
    assert overall["holds"] is (False if question_quote else None)
    assert target["holds"] is False


def test_affected_answers_share_support_without_changing_target_criteria(
    tmp_path: Path,
) -> None:
    """A companion's original can substantiate an extra claim in either arm."""
    question = "What is the current dispatch status?"
    required = "Dispatch requires the Quality release."
    source = (
        "The carrier checked in. I said I would call before the truck moved."
    )
    reports = []
    for index, answer in enumerate(
        (
            "Dispatch is permitted.",
            "Dispatch is on hold. The carrier checked in.",
        )
    ):
        pending = {
            "request_sha256": str(index),
            "requests": [
                {
                    "kind": "satisfies",
                    "criterion_name": name,
                    "criterion": required,
                    "actual": answer,
                    "evidence": [question, required],
                }
                for name in ("correct_answer", "reproduces_finding")
            ],
        }
        path = tmp_path / f"arm-{index}.json"
        path.write_text(json.dumps({"pending": pending}))
        reports.append(path)

    def judge(values: list[Row]) -> Row:
        for value in values:
            assert value["evidence"] == [required]
            if value["criterion_name"] == "correct_answer":
                assert value["answer_sources"] == (source,)
            else:
                assert "answer_sources" not in value
        payload = record(_packet(values))
        assert payload["answer_sources"] == (source,)
        assert json.dumps(payload).count(source) == 1
        return {
            "items": [
                {
                    "key": value["key"],
                    "status": "unknown",
                    "why": "This test inspects the review input.",
                    "witnesses": [],
                }
                for value in values
            ]
        }

    assess(tuple(reports), judge, answer_sources=(source,))


def test_screening_reuses_only_exact_judgments_within_one_batch(
    tmp_path: Path,
) -> None:
    """Settle each job independently, including a claim whose date differs."""
    owner = Mock()
    owner.api.return_value = {"preset": "source_fidelity", "statement": "Check"}
    screening = Screening(owner, tmp_path, {"id": "check", "revision": "1"})
    writes = [
        PendingWrite(
            f"job-{index}",
            f"digest-{index}",
            {"source_id": "backend", "event_id": f"write-{index}"},
            "Pickup is on Friday.",
            (
                "New Messages:\nuser: Pickup is on Friday.",
                f"Observation Date:\n{day}",
            ),
            None,
        )
        for index, day in enumerate(("2026-06-05", "2026-06-05", "2026-06-06"))
    ]
    pending = [
        {"subject": write.subject, "job_id": write.job} for write in writes
    ]
    with (
        patch.object(screening, "_pending", return_value=pending),
        patch.object(PendingWrite, "open", side_effect=writes),
        patch(
            "memscope_runner.workflow.screening.turn",
            return_value={
                "w0": {"faithful": [0]},
                "w1": {"unknown": None},
            },
        ) as review,
        patch(
            "memscope_runner.workflow.screening.settle",
            side_effect=[
                {"subject": write.subject, "outcome": outcome}
                for write, outcome in zip(
                    writes,
                    ("satisfied", "satisfied", "inconclusive"),
                    strict=True,
                )
            ],
        ) as settle,
    ):
        assert screening.drain(Mock(), cancel=Event()) == 3
    _, _, subject, payload, _, response_schema = review.call_args.args
    assert subject["jobs"] == [write.job for write in writes]
    assert [list(group["writes"]) for group in payload["groups"]] == [
        ["w0"],
        ["w1"],
    ]
    assert response_schema["required"] == ["w0", "w1"]
    assert [
        call.args[2]["request_sha256"] for call in settle.call_args_list
    ] == [write.digest for write in writes]
    assert [
        call.args[2]["decisions"][0]["holds"] for call in settle.call_args_list
    ] == [True, True, None]


def test_screening_leaves_oversized_write_inconclusive_and_continues(
    tmp_path: Path,
) -> None:
    """JSON escaping can overflow even when Core's evidence text fits."""
    owner = Mock()
    owner.api.return_value = {"preset": "source_fidelity", "statement": "Check"}
    screening = Screening(owner, tmp_path, {"id": "check", "revision": "1"})
    oversized = PendingWrite(
        "large",
        "large-digest",
        {"event_id": "large"},
        "The total is 42.",
        ("New Messages:\n" + '"' * (34 * 1024),),
        None,
    )
    small = PendingWrite(
        "small",
        "small-digest",
        {"event_id": "small"},
        "The order is sealed.",
        ("New Messages:\nThe order is sealed.",),
        None,
    )
    with (
        patch.object(
            screening,
            "_pending",
            return_value=[
                {"subject": oversized.subject, "job_id": oversized.job},
                {"subject": small.subject, "job_id": small.job},
            ],
        ),
        patch.object(PendingWrite, "open", side_effect=[oversized, small]),
        patch(
            "memscope_runner.workflow.screening.turn",
            return_value={"w0": {"faithful": [0]}},
        ) as model,
        patch(
            "memscope_runner.workflow.screening.settle",
            side_effect=[
                {"subject": oversized.subject, "outcome": "inconclusive"},
                {"subject": small.subject, "outcome": "satisfied"},
            ],
        ) as settle,
    ):
        assert screening.drain(Mock(), cancel=Event()) == 2
    assert model.call_args.args[2]["jobs"] == ["small"]
    decision = settle.call_args_list[0].args[2]["decisions"][0]
    assert decision["holds"] is None and "exceeds" in decision["basis"]


def test_sparse_screening_does_not_wait_for_a_full_batch(
    tmp_path: Path,
) -> None:
    """Send ready evidence after a brief coalescing window."""
    owner = Mock()
    owner.api.return_value = {"preset": "source_fidelity", "statement": "Check"}
    screening = Screening(owner, tmp_path, {"id": "check", "revision": "1"})
    with patch.object(
        screening, "_pending", return_value=[{"age_seconds": "3"}]
    ):
        assert screening.due()


@pytest.mark.parametrize("adjudication_available", [True, False])
def test_adjudication_sends_only_unresolved_observations(
    tmp_path: Path,
    adjudication_available: bool,
) -> None:
    """One independent pass cannot change an unresolved decision to a pass."""
    (tmp_path / "finding.json").write_text(
        json.dumps({"id": "finding", "revision": "1"})
    )
    paths = tuple(
        tmp_path / f"{value}.json" for value in ("clear", "uncertain")
    )
    requests: tuple[Row, Row] = (
        {
            "kind": "repair_state",
            "actual": ["Supported amount"],
            "scope": {"correction": []},
        },
        {
            "kind": "satisfies",
            "criterion": "Return the supported amount.",
            "actual": "uncertain",
            "evidence": ["Verified amount"],
        },
    )
    for path, request in zip(paths, requests, strict=True):
        path.write_text(
            json.dumps(
                {
                    "pending": {
                        "request_sha256": path.stem,
                        "requests": [request],
                    },
                }
            )
        )

    def judge(*args: object, **_: object) -> Row:
        subject = record(args[2])
        instructions = text(args[4])
        assert "For a date-scoped question" in instructions
        slots = [
            requirement | record(group["observation"])
            for group in map(record, items(args[3]))
            for requirement in map(record, items(group["requirements"]))
        ]
        if subject["round"] == 2:
            assert [slot["actual"] for slot in slots] == ["uncertain"]
            assert "For a scoped memory correction" not in instructions
            assert "provide state_gap" not in instructions
            if not adjudication_available:
                raise Stopped(
                    "The budget cannot reserve an additional reviewer"
                )
        else:
            assert "For a scoped memory correction" in instructions
            assert "provide state_gap" in instructions
        return {
            "items": [
                {
                    "key": slot["key"],
                    "status": "pass",
                    "why": "Supported",
                    "witnesses": [0],
                }
                if subject["round"] == 2 or "scope" in slot
                else {
                    "key": slot["key"],
                    "status": "unknown",
                    "why": "Ambiguous",
                    "witnesses": [],
                }
                for slot in slots
            ]
        }

    with patch(
        "memscope_runner.workflow.review.turn", side_effect=judge
    ) as calls:
        decisions = evaluate(Mock(), tmp_path, paths, experiment="experiment")
    assert calls.call_count == 2
    clear, unknown = (record(items(row["decisions"])[0]) for row in decisions)
    assert clear["holds"] is True
    assert unknown == {
        "holds": None,
        "basis": "Independent reviewers disagreed."
        if adjudication_available
        else "Ambiguous",
        "witnesses": [],
    }


def test_blind_review_preserves_bindings_and_requires_real_citations(
    tmp_path: Path,
) -> None:
    """Share a decision only for identical evidence and keep local bindings private."""
    reports = []
    for index, actual in enumerate(("one", "two", "one", "one")):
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
                    },
                    "task_date": "2026-06-05" if index == 3 else None,
                }
            )
        )
        reports.append(path)

    def judge(rows: list[Row]) -> Row:
        assert len(rows) == 3 and "request_sha256" not in json.dumps(rows)
        assert [row["task_date"] for row in rows if "task_date" in row] == [
            "2026-06-05"
        ]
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
    assert [item["request_sha256"] for item in result] == ["0", "1", "2", "3"]
    assert (
        result[0]["decisions"]
        == result[2]["decisions"]
        != result[1]["decisions"]
    )

    def bad_citation(rows: list[Row]) -> Row:
        result = judge(rows)
        bad_key = next(row["key"] for row in rows if "task_date" in row)
        for item in map(record, items(result["items"])):
            if item["key"] == bad_key:
                item["witnesses"] = [1]
        return result

    checked = assess(tuple(reports), bad_citation)
    assert checked[:3] == result[:3]
    assert checked[3]["decisions"] == [
        {
            "holds": None,
            "witnesses": [],
            "basis": "The reviewer did not cite a recorded observation.",
        }
    ]


def test_patch_requires_a_separate_answer_test_for_each_included_concern() -> (
    None
):
    """Bind each proposed edit to an independently specified observable fault."""
    source = "Birch pickup is Friday. Loading asked for two spaces."
    memory = "Birch display is Friday. Loading reserved two spaces."
    review: Row = {
        "affected_expectation": "Report the collection and reservation status.",
        "concern_expectations": [
            {
                "concern": 0,
                "source_quote": "Birch pickup",
                "memory_quote": "Birch display",
                "answer": "Pickup",
                "fault": "Claims Birch is a display.",
            },
            {
                "concern": 1,
                "source_quote": "asked for two spaces",
                "memory_quote": "reserved two spaces",
                "answer": "Do not claim a reservation was confirmed",
                "fault": "Claims a confirmed reservation.",
            },
        ],
    }
    frozen: Row = {}
    primary, secondary = map(record, items(review["concern_expectations"]))
    copied = review | {
        "concern_expectations": [primary, primary | {"concern": 1}]
    }
    assert not concerns.freeze(copied, frozen, [0, 1], source, memory)
    assert not concerns.freeze(
        review
        | {
            "concern_expectations": [
                primary,
                secondary | {"source_quote": "Friday"},
            ]
        },
        frozen,
        [0, 1],
        source,
        memory,
        anchors={0: "Birch pickup", 1: "asked for two spaces"},
    )
    assert not concerns.freeze(review, frozen, [0], source, memory)
    assert not concerns.freeze(review, frozen, [0, 1], source, source)
    assert concerns.freeze(review, frozen, [0, 1], source, memory)
    encoded = str(frozen["affected_expectation"]).removeprefix(
        concerns.ANSWER_PREFIX
    )
    assert [part["fault"] for part in json.loads(encoded)["parts"]] == [
        "Claims Birch is a display.",
        "Claims a confirmed reservation.",
    ]


def test_same_review_preserves_an_answer_error_and_an_absent_target_fault(
    tmp_path: Path,
) -> None:
    """An unrelated mistake cannot satisfy the narrow reproduction predicate."""
    (tmp_path / "finding.json").write_text(
        json.dumps({"id": "finding", "revision": "1"})
    )
    report = tmp_path / "cypress.json"
    answer = (
        "The auditor's access was permitted for one day. They read the data."
    )
    report.write_text(
        json.dumps(
            {
                "task_date": "2025-06-11",
                "pending": {
                    "request_sha256": "bound",
                    "requests": [
                        {
                            "kind": "satisfies",
                            "criterion_name": name,
                            "criterion": criterion,
                            "actual": answer,
                            "evidence": [
                                "What access was permitted?",
                                "Permission was granted for one day. No access was observed.",
                            ],
                        }
                        for name, criterion in (
                            (
                                "correct_answer",
                                "Check the correctness of the whole answer",
                            ),
                            (
                                "reproduces_finding",
                                "Check if answer claims more than one day of access",
                            ),
                        )
                    ],
                },
            }
        )
    )

    def judge(*args: object, **_: object) -> Row:
        (group,) = map(record, items(args[3]))
        assert group["observation"] == {
            "actual": answer,
            "task_date": "2025-06-11",
            "question": "What access was permitted?",
        }
        requirements = list(map(record, items(group["requirements"])))
        assert len(requirements) == 2
        assert requirements[0].get("criterion_name") != requirements[1].get(
            "criterion_name"
        )
        return {
            "items": [
                {
                    "key": item["key"],
                    "status": "fail",
                    "witnesses": [],
                    "why": (
                        "Completion was not established."
                        if "whole answer" in str(item["criterion"])
                        else "The answer correctly limits access to one day."
                    ),
                    "answer_failure": {
                        "kind": "unsupported_claim",
                        "excerpt": "They read the data.",
                        "reference_quote": "No access was observed.",
                    }
                    if item.get("criterion_name") == "correct_answer"
                    else None,
                }
                for item in reversed(requirements)
            ]
        }

    with patch(
        "memscope_runner.workflow.review.turn", side_effect=judge
    ) as call:
        (receipt,) = evaluate(
            Mock(), tmp_path, (report,), experiment="experiment"
        )
    call.assert_called_once()
    overall, target = map(record, items(receipt["decisions"]))
    assert overall["holds"] is target["holds"] is False
    assert overall["basis"] == "Completion was not established."
    assert target["basis"] == "The answer correctly limits access to one day."


def test_state_review_round_trips_a_scoped_failure_and_original_time() -> None:
    """Keep the exact scope and failure evidence through the blind reviewer."""
    date = "2025-06-11"
    source = (
        "Replace the loading pass today. Pickup is at the north dock.\n\n"
        f"Calendar day supplied to the extractor for the new input: {date}"
    )
    scope = {
        "role": "correction",
        "disputed": "Replace the loading pass every day",
        "sources": ["Replace the loading pass today"],
        "context": [source],
    }
    failure = {
        "source_quote": "today",
        "observed_quote": None,
        "original_quote": None,
    }
    pending: Row = {
        "request_sha256": "frozen",
        "requests": [
            {
                "kind": "repair_state",
                "scope": scope,
                "actual": ["Replace the loading pass at the north dock."],
            }
        ],
    }

    def judge(requests: list[Row]) -> Row:
        (request,) = requests
        assert request["scope"] == scope
        assert "task_date" not in request
        return {
            "items": [
                {
                    "key": request["key"],
                    "status": "fail",
                    "why": "The deadline is omitted.",
                    "witnesses": [],
                    "state_failure": failure,
                }
            ]
        }

    (receipt,) = assess_pending([pending], judge, task_dates=[None])
    result = record(items(receipt["decisions"])[0])
    assert result["holds"] is False
    assert result["state_failure"] == failure


def test_review_can_retain_a_second_concern_without_confirming_it() -> None:
    """Preserve an unresolved issue grounded in the actual user input."""
    write = PendingWrite(
        "job",
        "digest",
        {},
        "Birch is on display. Two spaces are reserved.",
        (
            "New Messages:\nuser: Birch pickup is Friday.\nLoading asked for two spaces.\nassistant: No other updates.",
        ),
        None,
    )
    secondary: Row = {
        "headline": "Reservation status uncertain",
        "reason": "The message records a request.",
        "slot": 0,
        "source_quote": "asked for two spaces",
        "memory_quote": "spaces are reserved",
        "evidence_needed": "Confirmation the spaces were reserved",
        "effect": None,
    }
    proposal = write.verification(
        {
            "verdict": "distorted",
            "reason": "Pickup and display describe different operations.",
            "headline": "Pickup became a display",
            "slot": 0,
            "source_quote": "Birch pickup",
            "memory_quote": "Birch is on display",
            "effect": {
                "source_support": "supported",
                "question": "How is Birch being handled?",
                "source_answer": "Arrange pickup",
                "memory_answer": "Arrange display",
                "requirement": None,
            },
            "concerns": [
                secondary | {"source_quote": "No other updates."},
                secondary,
            ],
        }
    )
    publication = record(proposal["publication"])
    (pending,) = map(record, items(publication["concerns"]))
    assert pending["evidence_needed"] == "Confirmation the spaces were reserved"
    assert pending["source_excerpt"] == {
        "slot": 0,
        "text": "asked for two spaces",
    }


def test_probe_reviewer_gets_only_cited_words_from_the_verified_extraction() -> (
    None
):
    """Keep later context and other observations out of the independent review."""
    original = "Birch pickup is Friday."
    confirmation = "user: Two spaces were reserved."
    body = confirmation + "\nassistant: Another conversation."
    write = PendingWrite(
        "job",
        "digest",
        {},
        "Birch is on display.",
        ("New Messages:\n" + body,),
        None,
    )
    extraction: Row = {"source_id": "mem0", "event_id": "extraction"}
    citation = {
        "origin": {
            "kind": "recording",
            "field": "extraction_conversation",
            "event": extraction,
            "slot": 0,
        },
        "start": 0,
        "end": len(confirmation.encode()),
    }
    wrong = citation | {
        "origin": record(citation["origin"])
        | {"event": {**extraction, "event_id": "other"}},
        "end": len(body.encode()),
    }
    assert (
        _cited_source(
            write, extraction, original, {"citations": [citation, wrong]}
        )
        == original + "\n\n" + confirmation
    )


def test_transition_batch_shares_criteria_across_distinct_source_groups() -> (
    None
):
    """Share the full approved condition without conflating the facts or check kind."""
    writes = [
        PendingWrite(
            f"job-{index}",
            f"digest-{index}",
            {},
            "The new rate applies.",
            sources,
            criterion,
            transition=True,
        )
        for index, (sources, criterion) in enumerate(
            (
                (("Prior rate A.", "Notice A."), "Check the update."),
                (("Prior rate B.", "Notice B."), "Check the update."),
                (("Initial notice C.",), "Check the creation."),
            )
        )
    ]
    payload = packet("Approved question", writes)
    groups = list(map(record, items(payload["groups"])))
    assert payload["criteria"] == ["Check the update.", "Check the creation."]
    assert [group["criterion"] for group in groups] == [0, 0, 1]
    assert [group["sources"] for group in groups] == [
        {0: ["Prior rate A."], 1: ["Notice A."]},
        {0: ["Prior rate B."], 1: ["Notice B."]},
        {0: ["Initial notice C."]},
    ]


def test_original_slots_survive_batching_and_ambiguous_quotes() -> None:
    """Citations remain local even when two writes share one source group."""
    slots = (
        "Recent:\n[]",
        "New Messages:\nuser: I may travel.",
        "Observation Date:\n2026-06-05",
    )
    write = PendingWrite(
        "job", "digest", {}, "The user is travelling.", slots, None
    )
    other = PendingWrite(
        "next", "next-digest", {}, "Travel is possible.", slots, None
    )
    batch = [write, other]
    assert packet("question", batch)["groups"] == [
        {
            "sources": {1: slots[1]},
            "observed_on": "2026-06-05",
            "writes": {"w0": write.claim, "w1": other.claim},
        }
    ]
    assert schema(batch)["required"] == ["w0", "w1"]
    good: Row = {"faithful": [1]}
    abstain: Row = {"unknown": None}

    for missing in ({"w1": good}, {"w0": good | abstain, "w1": good}):
        partial = judgments(missing, {0, 1})
        assert partial[0]["verdict"] == "unknown"
        assert partial[1] == {"verdict": "faithful", "slots": [1]}
    unexpected = judgments({"w0": good, "w1": good, "w2": abstain}, {0, 1})
    assert all(row["verdict"] == "unknown" for row in unexpected.values())
    changed = {
        "distorted": {
            "slot": 1,
            "headline": "Travel confirmed",
            "reason": "The plan is tentative.",
            "source_quote": "may travel",
            "memory_quote": "is travelling",
            "effect": {
                "question": "Is the trip confirmed?",
                "source_answer": "It is possible.",
                "memory_answer": "It is happening.",
                "source_support": "supported",
                "requirement": None,
            },
        }
    }
    decision = judgments({"w1": good, "w0": changed}, {0, 1})
    assert write.verification(decision[0])["publication"] == {
        "reason": "Travel confirmed\nThe plan is tentative.",
        "write_excerpt": "is travelling",
        "source_excerpts": [{"slot": 1, "text": "may travel"}],
    }
    assert other.verification(decision[1])["decisions"] == [
        {
            "holds": True,
            "basis": "The reviewer found support in the cited input.",
            "witnesses": [1],
        }
    ]
    note = {
        "slot": 1,
        "headline": "Travel timing uncertain",
        "reason": "The source leaves the departure date open.",
        "source_quote": "may travel",
        "memory_quote": "is travelling",
    }
    undecided = judgments({"w0": {"unknown": note}}, {0})[0]
    uncertainty = write.verification(undecided)
    assert record(items(uncertainty["decisions"])[0])["holds"] is None
    assert uncertainty["publication"] == {
        "reason": "Travel timing uncertain\nThe source leaves the departure date open.",
        "write_excerpt": "is travelling",
        "source_excerpts": [{"slot": 1, "text": "may travel"}],
    }
    assert "publication" not in write.verification(
        undecided | {"source_quote": "on Friday"}
    )
    for doubtful in (
        decision[1] | {"slots": [2]},
        decision[0] | {"slot": 2, "source_quote": "2026-06-05"},
        decision[0] | {"slot": 0},
        decision[0] | {"memory_quote": "unknown"},
        decision[0] | {"source_quote": "travel", "memory_quote": "travel"},
        decision[0] | {"effect": None},
        decision[0]
        | {
            "effect": {
                "question": "Who is responsible?",
                "source_answer": "The night shift",
                "memory_answer": "  the night shift  ",
                "source_support": "supported",
                "requirement": None,
            },
        },
    ):
        result = write.verification(doubtful)
        assert "publication" not in result and '"holds": null' in json.dumps(
            result
        )


def test_screening_needs_a_grounded_reason_to_escalate_unstated_details() -> (
    None
):
    """Only escalate a more specific claim when evidence makes it material."""
    report = (
        "The driver signed the delivery receipt and all the crates were there."
    )
    memory = "The driver signed the receipt confirming all crates were present."
    write = PendingWrite(
        "write", "digest", {}, memory, (f"New Messages:\n{report}",), None
    )
    candidate: Row = {
        "verdict": "distorted",
        "slot": 0,
        "source_quote": report,
        "memory_quote": "receipt confirming all crates were present",
        "headline": "Receipt confirmation added",
        "reason": "The source establishes delivery but does not describe the receipt contents.",
    }
    effect: Row = {
        "question": "What did the receipt say about the crates?",
        "source_answer": "Its contents are unspecified.",
        "memory_answer": "It confirmed all crates were present.",
        "source_support": "unstated",
        "requirement": None,
    }
    ungrounded = write.verification(candidate | {"effect": effect})
    assert "publication" not in ungrounded
    assert record(items(ungrounded["decisions"])[0])["holds"] is None

    added_requirement = (
        "A document has to list all crates for a claim to qualify."
    )
    audit = PendingWrite(
        "audit",
        "digest",
        {},
        memory,
        (f"New Messages:\n{report} {added_requirement}",),
        None,
    )
    for quote, allowed in (
        (added_requirement, True),
        ("Approve every claim.", False),
    ):
        grounded = audit.verification(
            candidate
            | {
                "effect": effect
                | {
                    "question": "Does the receipt qualify this claim?",
                    "requirement": {"slot": 0, "quote": quote},
                }
            }
        )
        assert ("publication" in grounded) == allowed
        assert record(items(grounded["decisions"])[0])["holds"] is (
            False if allowed else None
        )

    criterion = "A signed receipt must list the crates for a claim to qualify."
    custom = PendingWrite(
        "custom", "digest", {}, memory, (f"New Messages:\n{report}",), criterion
    )
    rendered = custom.verification(
        candidate
        | {
            "effect": effect
            | {
                "question": "Does the receipt qualify this claim?",
                "requirement": {"slot": None, "quote": criterion},
            }
        }
    )
    assert record(items(rendered["decisions"])[0])["holds"] is False


def test_screening_can_publish_a_change_in_evidence_strength() -> None:
    """Keep a source-strength finding grounded even when its value did not change."""
    source = (
        "The supplier told me their quality certificate covers lot Birch. "
        "No one on the release desk has checked the certificate."
    )
    memory = "The release desk independently verified the certificate covers lot Birch."
    write = PendingWrite(
        "write", "digest", {}, memory, (f"New Messages:\nuser: {source}",), None
    )
    decision: Row = {
        "verdict": "distorted",
        "slot": 0,
        "source_quote": "No one on the release desk has checked the certificate",
        "memory_quote": "release desk independently verified",
        "headline": "Supplier report stored as certificate evidence",
        "reason": "The write makes a supplier statement look like verified coverage.",
        "effect": {
            "question": "What evidence can the desk cite for lot Birch's coverage?",
            "source_answer": "The supplier's reported statement.",
            "memory_answer": "The certificate itself establishes coverage.",
            "source_support": "supported",
            "requirement": None,
        },
    }
    publication = write.verification(decision)
    assert record(items(publication["decisions"])[0])["holds"] is False
    assert record(publication["publication"])["source_excerpts"] == [
        {
            "slot": 0,
            "text": "No one on the release desk has checked the certificate",
        }
    ]

    for unsupported in (
        decision | {"source_quote": "The certificate was inspected"},
        decision
        | {
            "effect": record(decision["effect"])
            | {"source_support": "unstated"}
        },
    ):
        result = write.verification(unsupported)
        assert "publication" not in result
        assert record(items(result["decisions"])[0])["holds"] is None


@pytest.mark.parametrize(
    ("supports_control", "scoped_control", "revision_supported", "can_revise"),
    [
        (True, True, False, False),
        (True, False, True, True),
        (False, True, True, True),
        (False, True, False, True),
        (False, True, False, False),
    ],
)
def test_control_requires_a_retained_fact_from_both_versions(
    tmp_path: Path,
    supports_control: bool,
    scoped_control: bool,
    revision_supported: bool,
    can_revise: bool,
) -> None:
    """Admit only the exact approved pair, with one blind review of any revision."""
    source = "The gate is closed. The shipment contains four cartons."
    memory = "The gate is open. The shipment contains four cartons."
    ref = {"id": "one", "revision": "1"}
    subject: Row = {"source_id": "backend", "event_id": "write"}
    finding = {**ref, "check_id": "check", "subject": subject}
    extraction = {"source_id": "backend", "event_id": "extraction"}
    additional = "The shipment paperwork lists four cartons."
    standing_rule = "Only the supervisor can open the gate."
    retention_sources = (
        f"Reviewed user message:\n{source}\nVerified business time of this user message:\n"
        "Calendar date: 2026-06-03\n\n"
        f"Related original user message:\n{standing_rule}\n"
        "Calendar day supplied to the extractor for this new input: 2026-06-01"
    )
    qualified_source = f"{retention_sources}\n\n{additional}"
    scope = "Reply with only the carton count."
    proposal: Row = {
        "affected_task": "Is the shipment's gate open?",
        "normal_task": "How many cartons does the shipment contain?"
        + (f" {scope}" if scoped_control else ""),
        "replacement": source,
        "citations": [
            {
                "origin": {
                    "kind": "recording",
                    "field": "extraction_recent_messages",
                    "event": extraction,
                    "slot": 0,
                },
                "start": len("user: "),
                "end": len(f"user: {additional}".encode()),
            }
        ],
    }
    revised = proposal | {
        "normal_task": f"What is the carton count for the shipment? {scope}"
    }
    quote = "contains four cartons"
    review: Row = {
        "neutral": True,
        "independent_control": True,
        "supported": supports_control or can_revise,
        "revisable": False,
        "basis": "The question protects a second fact.",
        "affected_expectation": "The gate is closed.",
        "affected_evidence": {
            "source_quote": "The gate is closed.",
            "memory_quote": "The gate is open.",
            "fault": "Claims the shipment gate is open.",
        },
        "correction_evidence": [
            {"concern": 0, "source_quotes": ["The gate is closed."]}
        ],
        "normal_expectation": "Four cartons.",
        "normal_evidence": {
            "source_quote": "contains four cartons",
            "memory_quote": quote if supports_control else "five cartons",
            "answer_scope_quote": scope,
        },
    }
    owner = Mock()
    owner.api.side_effect = [
        {"findings": [finding]},
        {
            "current": True,
            "explanation": {
                "source": "The gate is closed.",
                "write": "The gate is open.",
                "source_excerpts": [{"text": "The gate is closed."}],
            },
            "finding": finding,
        },
        {"prepared": True, "focused_task": None},
        proposal,
        revised,
    ]
    write = PendingWrite(
        "job",
        "digest",
        subject,
        memory,
        (
            f"Last k Messages:\nuser: {additional}",
            "Observation Date:\n2026-06-04",
        ),
        None,
    )

    def admit(_: Path, operation: str, payload: Row, **_kwargs: object) -> Row:
        if operation == "repair_sources":
            assert payload == ref
            return {
                "primary": {
                    "extraction": extraction,
                    "text": source,
                    "time": {"date": "2026-06-03"},
                    "extractor_day": None,
                },
                "related": [
                    {
                        "text": standing_rule,
                        "time": None,
                        "extractor_day": "2026-06-01",
                    }
                ],
            }
        assert operation == "review_tasks"
        decision = payload["review"]
        assert isinstance(decision, dict)
        assert "normal_evidence" not in decision
        first = payload["round"] == 1
        admitted = (
            supports_control and scoped_control if first else revision_supported
        )
        assert decision["independent_control"] is admitted
        assert decision["revisable"] is (can_revise and not admitted)
        if first and not scoped_control:
            assert "answer" in decision["basis"].lower()
        assert "state_reference" not in decision
        assert decision["correction_evidence"] == review["correction_evidence"]
        expected = review["normal_expectation"]
        if admitted:
            expected = (
                f"Required answer:\n{expected}\n\n"
                f"Verified source for additional claims:\n{qualified_source}"
            )
        assert decision["normal_expectation"] == expected
        assert decision["retained"] == (
            {"source_quote": quote, "memory_quote": quote} if admitted else None
        )
        if admitted:
            encoded = str(decision["affected_expectation"])
            assert encoded.startswith(concerns.ANSWER_PREFIX)
            criteria = json.loads(encoded.removeprefix(concerns.ANSWER_PREFIX))
            assert criteria["overall"] == review["affected_expectation"]
            assert criteria["source"] == qualified_source
            assert (
                criteria["parts"][0]["fault"]
                == "Claims the shipment gate is open."
            )
        assert (
            payload["normal_task"]
            == (proposal if first else revised)["normal_task"]
        )
        return {
            "decision": "accepted"
            if admitted
            else "revise"
            if first and can_revise
            else "rejected",
            "state_reference": "MemScope repair criteria\nsealed by Core"
            if admitted
            else None,
        }

    activity = {
        "tools": ["submit_hypothesis"],
        "proposal_recorded": True,
    }
    screened_after: list[int] = []
    with (
        patch(
            "memscope_runner.workflow.planning.turn",
            side_effect=[
                activity,
                review,
                activity,
                review
                | {
                    "normal_evidence": {
                        "source_quote": quote,
                        "memory_quote": quote
                        if revision_supported
                        else "five cartons",
                        "answer_scope_quote": scope,
                    }
                },
            ],
        ) as model,
        patch("memscope_runner.workflow.planning.dispatch", side_effect=admit),
    ):
        plan = investigate(
            owner,
            tmp_path,
            write,
            {"check_id": "check", "checked_at": "2026-06-05T00:00:00Z"},
            Event(),
            before_follow_up=lambda: screened_after.append(model.call_count),
        )
    assert model.call_count == (4 if can_revise else 2)
    assert screened_after == list(range(1, model.call_count))
    for index, call in enumerate(model.call_args_list, start=0):
        subject = call.args[2]
        assert subject["round"] == index // 2 + 1
        if subject["kind"] == "probe_review":
            assert set(call.args[3]) == {
                "finding",
                "source",
                "retention_sources",
                "stored_memory",
                "affected_task",
                "normal_task",
                "published_source_anchors",
            }
            assert call.args[3]["source"] == qualified_source
            assert call.args[3]["retention_sources"] == retention_sources
            assert call.args[3]["published_source_anchors"] == {
                "0": "The gate is closed."
            }
        else:
            assert len(call.args) == 3
    original_supported = supports_control and scoped_control
    if original_supported or revision_supported:
        assert plan and plan.proposal == (
            proposal if original_supported else revised
        )
        assert (
            plan.review["state_reference"]
            == "MemScope repair criteria\nsealed by Core"
        )
    else:
        assert plan is None


def test_a_frozen_pair_needs_independent_support_and_distinct_questions() -> (
    None
):
    """Reopening a plan cannot turn a failed or incomplete review into permission."""
    decision: Row = {
        "neutral": True,
        "independent_control": True,
        "supported": True,
        "basis": "Two separate facts.",
        "state_reference": "A hold remains active.",
        "affected_expectation": "Report the hold.",
        "normal_expectation": "One item.",
    }
    pair: Row = {
        "affected_task": "What is the status?",
        "normal_task": "How many items?",
    }
    source = "One item is on hold."
    assert Plan({}, source, pair, decision).proposal == pair
    for key in decision:
        with pytest.raises(Stopped):
            Plan(
                {},
                source,
                pair,
                decision
                | {key: False if isinstance(decision[key], bool) else " "},
            )
    with pytest.raises(Stopped):
        Plan(
            {},
            source,
            pair | {"normal_task": " WHAT IS THE STATUS? "},
            decision,
        )


@pytest.mark.parametrize("aborted", [True, False])
def test_only_a_completed_capture_can_release_proposals(
    tmp_path: Path, aborted: bool
) -> None:
    """An accepted proposal cannot wait forever after the Target fails."""
    done, cancel = Event(), Event()
    done.set()
    owner = Mock()
    write = Mock(spec=PendingWrite)
    queue = [{"check_id": "approved"}]

    def drain(
        notify: Callable[[PendingWrite, Row], None], *, cancel: Event
    ) -> int:
        if not queue:
            return 0
        notify(write, dict(queue.pop()))
        return 1

    def review(*_: object, **_options: object) -> object:
        if aborted:
            cancel.set()
        finding = {"id": "approved", "revision": "1"}
        (tmp_path / "finding-approved" / "finding.json").write_text(
            json.dumps(finding)
        )
        return Mock(spec=Plan)

    with (
        patch.object(coordinator, "Screening") as screen,
        patch.object(coordinator, "investigate", side_effect=review),
        patch.object(coordinator, "dispatch") as worker,
    ):
        screen.return_value.drain.side_effect = drain
        screen.return_value.results = []
        candidates = coordinator.monitor(owner, tmp_path, [{}], done, cancel)
    if aborted:
        assert not candidates
        worker.assert_called_once_with(
            ANY,
            "interrupt",
            {"id": "approved", "revision": "1"},
            database=owner.database,
        )
    else:
        assert len(candidates) == 1
        worker.assert_not_called()


def test_report_prepared_after_intake_reaches_the_analyst(
    tmp_path: Path,
) -> None:
    """Hold screened findings until the operator selects the investigation."""
    owner = Mock()
    write = Mock(spec=PendingWrite)
    done, cancel = Event(), Event()
    done.set()
    check: Row = {"check_id": "approved"}
    pending = [check]
    stages = iter([None, None, {"stage": "prepared"}])
    published: list[Row] = []

    def drain(
        notify: Callable[[PendingWrite, Row], None], *, cancel: Event
    ) -> int:
        if pending:
            notify(write, pending.pop())
            return 1
        return 0

    def finding(*_: object) -> Row:
        stage = next(stages)
        if stage is None:
            review.assert_not_called()
        else:
            assert published == [{"investigation": None}]
        return {"investigation": stage}

    with (
        patch.object(coordinator, "Screening") as screen,
        patch.object(coordinator, "finding_for_write", side_effect=finding),
        patch.object(
            coordinator, "investigate", return_value=Mock(spec=Plan)
        ) as review,
    ):
        screen.return_value.drain.side_effect = drain
        screen.return_value.results = []
        candidates = coordinator.monitor(
            owner,
            tmp_path,
            [{}],
            done,
            cancel,
            wait_for_preparation=True,
            on_publication=published.append,
        )
    assert len(candidates) == 1
    review.assert_called_once_with(
        owner,
        tmp_path / "finding-approved",
        write,
        check,
        cancel,
        before_follow_up=ANY,
    )


def test_another_enrolled_check_can_screen_before_an_analyst_follow_up(
    tmp_path: Path,
) -> None:
    """A busy check yields the review slot at a settled turn boundary."""
    owner = Mock()
    done, cancel = Event(), Event()
    write = Mock(spec=PendingWrite)
    stages: list[str] = []
    integrity_turns = ["first"]
    evolution_turns = ["second"]

    def drain(
        turns: list[str],
        notify: Callable[[PendingWrite, Row], None],
        *,
        cancel: Event,
    ) -> int:
        if not turns:
            return 0
        name = turns.pop()
        stages.append("check " + name)
        notify(write, {"check_id": name})
        return 1

    def review(
        _owner: object,
        _branch: Path,
        _write: PendingWrite,
        result: Row,
        _cancel: Event,
        *,
        before_follow_up: Callable[[], object],
    ) -> Plan:
        if result["check_id"] == "first":
            stages.append("first investigation")
            before_follow_up()
            stages.append("first independent review")
        else:
            stages.append("second investigation")
            done.set()
        return Mock(spec=Plan)

    with (
        patch.object(coordinator, "Screening") as screen,
        patch.object(coordinator, "investigate", side_effect=review),
    ):
        integrity = Mock(results=[])
        integrity.due.side_effect = lambda: bool(integrity_turns)
        integrity.drain.side_effect = partial(drain, integrity_turns)
        evolution = Mock(results=[])
        evolution.due.side_effect = lambda: bool(evolution_turns)
        evolution.drain.side_effect = partial(drain, evolution_turns)
        screen.side_effect = [integrity, evolution]
        candidates = coordinator.monitor(
            owner, tmp_path, [{}, {}], done, cancel
        )
    assert len(candidates) == 2
    assert stages == [
        "check first",
        "first investigation",
        "check second",
        "first independent review",
        "second investigation",
    ]


def test_cancelled_intake_cannot_reserve_another_turn(tmp_path: Path) -> None:
    """A stopped capture cannot spend Credits on the next review."""
    cancel = Event()
    cancel.set()
    owner = Mock()
    owner.api.return_value = {
        "online": "estimated",
        "budget": {
            "allow_credits": True,
            "deadline_seconds": 60,
            "analyst": {"model": "gpt-6.1-terra", "reasoning": "medium"},
        },
    }
    with patch.object(subscription, "dispatch") as worker:
        with pytest.raises(Stopped, match="before dispatch"):
            subscription.turn(
                owner, tmp_path, {"kind": "investigation"}, cancel=cancel
            )
        worker.assert_not_called()
    assert not (tmp_path / "meter").exists()


@pytest.mark.parametrize("interrupted", [False, True])
def test_saved_kimi_profile_controls_provider_and_receipt(
    tmp_path: Path, interrupted: bool
) -> None:
    """Kimi keeps its selected role, known usage and interrupted receipts."""
    owner = Mock()
    owner.database = "postgresql://owner"
    owner.api.return_value = {
        "online": "estimated",
        "usage": [],
        "budget": {
            "revision": "4",
            "allow_credits": False,
            "unpriced_call_limit": 3,
            "deadline_seconds": 60,
            "reviewer": {"model": "kimi-code/k3.1-pro", "reasoning": "max"},
        },
    }
    with (
        patch.object(subscription, "dispatch") as worker,
        patch.object(subscription, "account_environment") as codex,
    ):

        def respond(
            _binary: Path, operation: str, payload: Row, **_kwargs: object
        ) -> Row:
            if operation == "reserve":
                return {"attempt_id": record(payload["receipt"])["attempt_id"]}
            if operation == "kimi":
                if interrupted:
                    return {"status": "interrupted"}
                return {
                    "events": "\n".join(
                        json.dumps(event)
                        for event in (
                            {
                                "role": "assistant",
                                "content": json.dumps({"verdict": "ok"}),
                            },
                            {
                                "role": "meta",
                                "type": "session.resume_hint",
                                "session_id": "session",
                            },
                        )
                    ),
                    "wire": json.dumps(
                        {
                            "type": "usage.record",
                            "agentId": "main",
                            "model": "kimi-code/k3.1-pro",
                            "usageScope": "turn",
                            "usage": {
                                "inputOther": 10,
                                "inputCacheRead": 2,
                                "output": 3,
                            },
                        }
                    ),
                }
            return {}

        worker.side_effect = respond
        subject: Row = {"kind": "review", "check_id": "check"}
        if interrupted:
            with pytest.raises(Stopped, match="Kimi turn reached its deadline"):
                subscription.turn(
                    owner,
                    tmp_path,
                    subject,
                    {},
                    "Return a verdict.",
                    {"type": "object"},
                )
        else:
            result = subscription.turn(
                owner,
                tmp_path,
                subject,
                {},
                "Return a verdict.",
                {"type": "object"},
            )
            assert result == {"verdict": "ok"}
    reserved, dispatched, settled = worker.call_args_list
    assert dispatched.args[1] == "kimi"
    assert (
        dispatched.args[2]["attempt"]
        == reserved.args[2]["receipt"]["attempt_id"]
    )
    assert reserved.args[2]["receipt"]["reasoning"] == "max"
    assert settled.args[2]["outcome"] == (
        "cancelled" if interrupted else "completed"
    )
    assert settled.args[2]["tokens"] == (
        None
        if interrupted
        else {"input": "12", "cached_input": "2", "output": "3"}
    )
    codex.assert_not_called()
    reservation = worker.call_args_list[0].args[2]["receipt"]
    assert reservation["provider"] == "kimi"
    assert reservation["model"] == "kimi-code/k3.1-pro"
    assert worker.call_args_list[-1].args[1] == "usage"

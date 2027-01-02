"""Package a completed Memory Usage walkthrough for the static REPLAY."""

import argparse
import json
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from benchmarks.walkthrough.desk import render_answer
from benchmarks.walkthrough.export_preview import (
    clean_event,
    read,
    task_payload,
    time_of,
)

SCENARIOS = {
    "scope-recall-combined": {
        "expected_answer": "badge-admin@company.com, security-signoff@company.com",
        "required": ("badge-admin@company.com", "security-signoff@company.com"),
    },
    "recall-drone-report": {
        "expected_answer": "40.0 kilograms",
        "required": ("40.0 kilograms",),
    },
}


def one(pattern: str, root: Path, *, excluded: str | None = None) -> Path:
    """Require exactly one evidence artifact for an unambiguous archive."""
    matches = tuple(
        path
        for path in root.glob(pattern)
        if excluded is None or not path.name.startswith(excluded)
    )
    if len(matches) != 1:
        raise ValueError(
            f"Expected one {pattern} artifact, found {len(matches)}"
        )
    return matches[0]


def frame(run: dict[str, Any]) -> dict[str, Any]:
    """Decode the captured Benchmark Agent task frame."""
    return task_payload({"observation": {"payload": run["start"]}})


def receipt(
    run: dict[str, Any], event_id: str, events: list[dict[str, Any]]
) -> float:
    """Find one run endpoint's original receipt time."""
    event = next(
        row for row in events if row["observation"]["event_id"] == event_id
    )
    return time_of(event["received_at"])


def meter(case: Path) -> list[dict[str, Any]]:
    """Retain actual reviewer token receipts without private request payloads."""
    records = []
    for path in sorted((case / "meter").glob("*.receipt.json")):
        receipt = read(path)
        counts = receipt.get("tokens")
        complete = receipt["outcome"] == "completed" and counts is not None
        records.append(
            {
                "at": path.stat().st_mtime,
                "analyst": receipt["subject"]["kind"] == "investigation",
                "recheck": None,
                "tokens": [
                    int(counts[key])
                    for key in ("input", "cached_input", "output")
                ]
                if complete
                else None,
                "elapsed": int(receipt["elapsed_ms"]),
                "credits": None,
                "usd": None,
            }
        )
    return records


def triggers(result: dict[str, Any], criterion: str) -> dict[str, Any]:
    """Describe the exact approved Memory Usage check for the preview editor."""
    definition = {
        "statement": criterion,
        "preset": "context_coverage",
        "question": {"kind": "custom", "text": criterion},
        "investigation": {
            "question": "",
            "trigger": "manual",
            "initial_evidence": [],
        },
        "attestation_allowed": False,
        "empty_reference_allowed": False,
        "fact_supply_verified": False,
    }
    return {
        "templates": [
            {
                "name": "Memory Usage",
                "source_kind": "execution",
                "subject_kind": "context_use",
                "continuous": True,
                "custom_question": True,
                "requires_reference": False,
                "preset": "context_coverage",
                "statement": criterion,
                "question": {"kind": "custom", "text": criterion},
                "investigation_evidence": [],
                "investigation": {
                    "question": "",
                    "trigger": "manual",
                    "initial_evidence": [],
                },
            }
        ],
        "sources": [
            {"id": "intake-backend", "kind": "backend"},
            {"id": "intake-execution", "kind": "execution"},
        ],
        "approvals": [
            {
                "binding": {
                    "check": result["check"],
                    "name": "Memory Usage",
                    "source_id": result["subject"]["source_id"],
                    "subject_kind": "context_use",
                    "mode": "continuous",
                    "requires_reference": False,
                },
                "definition": definition,
            }
        ],
    }


def comparison_check(
    experiment_id: str,
    role: str,
    name: str,
    statement: str,
    preset: str,
    expected: str,
    observed: dict[str, Any],
    through: str,
) -> dict[str, Any]:
    """Record a deterministic comparison check against the approved expectation."""
    identity = f"{experiment_id}:{role}"
    return {
        "check_id": str(uuid5(NAMESPACE_URL, f"result:{identity}")),
        "check": {
            "id": str(uuid5(NAMESPACE_URL, f"approval:{identity}")),
            "revision": "1",
        },
        "check_name": name,
        "explanation": {
            "statement": statement,
            "preset": preset,
            "question": {"kind": "custom", "text": statement},
            "investigation": None,
            "attestation_allowed": False,
            "empty_reference_allowed": False,
            "fact_supply_verified": False,
        },
        "observed": observed,
        "through": through,
        "expected": expected,
        "actual": expected,
        "gaps": [],
    }


def comparison_arms(
    experiment_id: str,
    criterion: str,
    original_through: str,
    repaired_through: str,
    recalled: int,
    repaired_recalls: int,
) -> dict[str, Any]:
    """Compare the captured original and repaired context and answer behavior."""
    behavior_statement = (
        "The answer must satisfy the independent task expectation. The original "
        "copy must reproduce the diagnosed omission, and the repaired copy must "
        "resolve it."
    )

    def arm(
        copy: str,
        expected: str,
        through: str,
        memories: int,
        confirmation: bool,
    ) -> dict[str, Any]:
        return {
            "state": comparison_check(
                experiment_id,
                f"{copy}:context",
                "Memory context",
                criterion,
                "context_coverage",
                expected,
                {"kind": "memory_snapshot", "memories": memories},
                through,
            ),
            "behavior": comparison_check(
                experiment_id,
                f"{copy}:answer",
                "Task behavior",
                behavior_statement,
                "task_behavior",
                expected,
                {"kind": "task_result", "outcome": "completed"},
                through,
            ),
            "regression": comparison_check(
                experiment_id,
                f"{copy}:confirmation",
                "Repair confirmation",
                "The separate confirmation answer must satisfy the independent task expectation.",
                "task_behavior",
                "satisfied",
                {"kind": "task_result", "outcome": "completed"},
                through,
            )
            if confirmation
            else None,
            "capture_gaps": [],
        }

    return {
        "control": arm(
            "original", "violated", original_through, recalled, False
        ),
        "treatment": arm(
            "repaired", "satisfied", repaired_through, repaired_recalls, True
        ),
    }


def packaged(root: Path, name: str) -> dict[str, Any]:
    """Build one portable timeline from an actual Memory Usage run."""
    case = root / "case"
    scenario = read(
        Path(__file__).resolve().parents[2]
        / "web/demo/recordings"
        / f"{name}.json"
    )
    expectation = SCENARIOS[name]
    pending_path = one("usage-*.json", case, excluded="usage-result-")
    result_path = one("usage-result-*.json", case)
    pending = read(pending_path)["pending"]
    published = read(result_path)
    result = published["result"]
    publication = published["verification"]["publication"]
    request = pending["requests"][0]
    if (
        result["outcome"] != "violated"
        or request["criterion_name"] != "memory_usage"
    ):
        raise ValueError(
            "The Memory Usage violation is not independently confirmed"
        )

    source = read(case / "origin/journal.json")
    events = sorted(source["events"], key=lambda event: int(event["position"]))
    starts = {
        (
            row["observation"]["session_id"],
            task_payload(row).get("question"),
        ): row
        for row in events
        if row["observation"]["payload"]["kind"] == "task_started"
    }
    ends = {
        row["observation"]["run_id"]: row
        for row in events
        if row["observation"]["payload"]["kind"] == "task_result"
    }
    transcript = [
        json.loads(line)
        for line in (case / "conversation.jsonl").read_text().splitlines()
    ]
    authored = [
        (session["id"], turn["text"])
        for session in scenario["sessions"]
        for turn in session["turns"]
    ]
    captured = [(turn["session"], turn["text"]) for turn in transcript[::2]]
    if captured != [
        *authored,
        ("follow-up-0", scenario["follow_up"]["prompt"]),
    ]:
        raise ValueError(
            "The conversation does not match the fictional scenario"
        )

    retry_path = one("usage_retry_*/retry.json", root)
    retry_root = retry_path.parent
    retry = read(retry_path)
    retry_events = sorted(
        retry["events"], key=lambda event: int(event["position"])
    )
    execution = read(retry_root / "execution.json")
    binding = read(retry_root / "retry-origin.json")
    normal = read(retry_root / "normal-run.json")
    primary = retry["run"]
    original_request = binding["original"]
    if binding["retry"] != frame(primary)["request_id"]:
        raise ValueError("The isolated retry identity does not match its task")
    experiment_id = str(UUID(binding["retry"]))
    original_start = starts["follow-up-0", scenario["follow_up"]["prompt"]]
    original_frame = task_payload(original_start)
    if original_frame["request_id"] != original_request:
        raise ValueError("The original task and retry binding do not match")
    if frame(primary)["question"] != original_frame["question"]:
        raise ValueError("The retry changed the original question")
    if frame(normal)["question"] != scenario["repair_follow_up"]:
        raise ValueError(
            "The confirmation question does not match the scenario"
        )

    original_answer = transcript[-1]["text"]
    repaired_answer = primary["result"]["output"]
    confirmation_answer = normal["result"]["output"]
    if (
        original_answer
        != ends[original_start["observation"]["run_id"]]["observation"][
            "payload"
        ]["output"]
    ):
        raise ValueError("The original transcript and Journal answers differ")
    for answer in (repaired_answer, confirmation_answer):
        if any(fragment not in answer for fragment in expectation["required"]):
            raise ValueError(
                "A repaired answer misses the independent expectation"
            )
    if original_answer == repaired_answer:
        raise ValueError("The Memory Usage run has no behavior contrast")

    original_recall = original_frame["recall"]
    repair_recall = frame(primary)["recall"]
    if (original_recall["top_k"], original_recall["limit"]) == (
        repair_recall["top_k"],
        repair_recall["limit"],
    ):
        raise ValueError(
            "The recall patch does not change the submitted context"
        )
    actual = json.loads(request["actual"])
    if actual["current_user_request"] != original_frame["question"]:
        raise ValueError("The independent review inspected another question")
    subject_event = next(
        row
        for row in events
        if row["source_id"] == result["subject"]["source_id"]
        and row["observation"]["event_id"] == result["subject"]["event_id"]
    )
    context = subject_event["observation"]["payload"]
    if context["kind"] != "context_use":
        raise ValueError(
            "The Finding does not reference a captured model request"
        )
    submitted = [
        memory["injected"]["text"]
        for memory in context["memories"]
        if memory["injected"]["status"] == "available"
    ]
    if actual["submitted_memories"] != submitted:
        raise ValueError("The independent review and captured context differ")

    finding_id = str(
        uuid5(NAMESPACE_URL, f"memscope:memory-usage:{result['check_id']}")
    )
    ready_ms = round(execution["ready_ns"] / 1_000_000)
    elapsed_ms = round(execution["elapsed_ns"] / 1_000_000)
    primary_start_ms = receipt(
        primary, primary["start"]["event_id"], retry_events
    )
    primary_result_ms = receipt(
        primary, primary["result"]["event_id"], retry_events
    )
    normal_start_ms = receipt(normal, normal["start"]["event_id"], retry_events)
    normal_result_ms = receipt(
        normal, normal["result"]["event_id"], retry_events
    )
    recheck = {
        "target_label": "Isolated recall copy",
        "expires_at": str(
            int(retry_root.joinpath("execution.json").stat().st_mtime) + 600
        ),
        "state": "verified",
        "recheck": {
            "state": "satisfied",
            "behavior": "satisfied",
            "regression": "satisfied",
            "capture_complete": True,
        },
    }
    finding = {
        "entry": {
            "id": finding_id,
            "revision": "1",
            "check_id": result["check_id"],
            "check": result["check"],
            "check_name": "Memory Usage",
            "subject_kind": "context_use",
            "has_comparison": False,
            "investigation": {"stage": "prepared"},
            "subject": result["subject"],
            "through": result["through"],
            "checked_at": result["checked_at"],
            "summary": publication["reason"],
        },
        "explanation": {
            "reason": publication["reason"],
            "write_excerpt": None,
            "source_excerpts": [],
            "usage": publication["usage"],
        },
        "seen": time_of(result["checked_at"]),
        "ready": result_path.stat().st_mtime,
        "proposal": None,
        "comparison": {
            "reference": {"id": experiment_id, "revision": "1"},
            "goal": "recovery",
            "outcome": "passed",
            **comparison_arms(
                experiment_id,
                request["criterion"],
                result["through"],
                str(retry["through"]),
                len(actual["recalled_memories"]),
                len(primary["recalls"]["searches"][0]["hits"]),
            ),
        },
        "stops": [],
        "recheck": recheck,
        "repairTiming": {
            "commitMs": ready_ms,
            "recheckStartMs": ready_ms
            + round((primary_result_ms - primary_start_ms) * 1000),
            "verifiedMs": elapsed_ms,
        },
        "usage_repair": {
            "experiment_id": experiment_id,
            "request_id": original_request,
            "question": original_frame["question"],
            "original_answer": original_answer,
            "expected_answer": expectation["expected_answer"],
            "repaired_answer": repaired_answer,
            "confirmation_question": frame(normal)["question"],
            "confirmation_answer": confirmation_answer,
            "original_recall": {
                "top_k": original_recall["top_k"],
                "limit": original_recall["limit"],
            },
            "repair_recall": {
                "top_k": repair_recall["top_k"],
                "limit": repair_recall["limit"],
            },
        },
    }

    attachments: list[dict[str, Any]] = []
    turns = []
    for user, reply in zip(transcript[::2], transcript[1::2], strict=True):
        start = starts[user["session"], user["text"]]
        result_event = ends[start["observation"]["run_id"]]
        turn = {
            "prompt": user["text"],
            "input": start["position"],
            "result": result_event["position"],
            "html": render_answer(reply["text"]),
        }
        if user["text"] == scenario["follow_up"]["prompt"]:
            turn["hold"] = {
                "id": original_request,
                "reason": "memory_usage",
                "findings": [finding_id],
                "canRetry": True,
            }
        turns.append(turn)

    usage = meter(case)
    usage.append(
        {
            "at": retry_root.joinpath("execution.json").stat().st_mtime,
            "analyst": False,
            "recheck": finding_id,
            "tokens": None,
            "elapsed": elapsed_ms,
            "credits": None,
            "usd": None,
        }
    )
    return {
        "events": [clean_event(event, events, attachments) for event in events],
        "attachments": attachments,
        "turns": turns,
        "findings": [finding],
        "check_jobs": {result["check_id"]: pending["job_id"]},
        "checks": [result],
        "triggers": triggers(result, request["criterion"]),
        "usage": usage,
        "retries": [
            {
                "id": original_request,
                "comparison": experiment_id,
                "events": [
                    clean_event(event, retry_events, attachments)
                    for event in retry_events
                ],
                "html": render_answer(repaired_answer),
                "readyMs": ready_ms,
                "replyMs": ready_ms
                + round((primary_result_ms - primary_start_ms) * 1000),
                "elapsedMs": elapsed_ms,
                "followUp": {
                    "prompt": frame(normal)["question"],
                    "html": render_answer(confirmation_answer),
                    "readyMs": ready_ms
                    + round((normal_start_ms - primary_start_ms) * 1000),
                    "elapsedMs": round(
                        (normal_result_ms - normal_start_ms) * 1000
                    ),
                },
            }
        ],
    }


def main() -> None:
    """Export one opted-in Memory Usage recording."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fixture = packaged(args.run.resolve(), args.scenario)
    args.output.write_text(
        json.dumps(fixture, ensure_ascii=False, separators=(",", ":")) + "\n"
    )


if __name__ == "__main__":
    main()

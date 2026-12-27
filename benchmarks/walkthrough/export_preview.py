"""Package the public evidence from one completed fictional REPLAY run."""

import argparse
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from benchmarks.walkthrough.desk import render_answer

SCENARIOS = {
    "dispatch": "memory-integrity/dispatch.json",
    "disclosure": "memory-integrity/disclosure.json",
    "cedar-runner-rates": "memory-evolution/cedar-runner-rates.json",
}


def read(path: Path) -> Any:
    """Load one artifact written by the walkthrough."""
    return json.loads(path.read_text(encoding="utf-8"))


def time_of(value: str) -> float:
    """Read Journal receipt timestamps in UTC."""
    stamp = datetime.fromisoformat(value)
    return stamp.replace(tzinfo=stamp.tzinfo or UTC).timestamp()


def task_payload(event: dict[str, Any]) -> dict[str, Any]:
    """Return the captured task frame without assigning missing fields."""
    value = event["observation"]["payload"]["input"]
    if value["status"] != "available":
        return {}
    try:
        decoded = json.loads(value["text"])
    except json.JSONDecodeError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def clean_event(event: dict[str, Any]) -> dict[str, Any]:
    """Publish recorded evidence fields and omit unreviewed model envelopes."""
    fields = (
        "source_id",
        "position",
        "received_at",
        "observation",
        "observed_version_id",
        "operation_event_id",
        "operation_writes",
        "recall_versions",
    )
    data = {key: event[key] for key in fields if key in event}
    payload = data["observation"]["payload"]
    if payload["kind"] == "context_use":
        payload["request"] = payload["response"] = {"status": "not_captured"}
    elif payload["kind"] == "operation":
        payload["inputs"].pop("request", None)
        for key in ("recent_messages", "existing_memories"):
            # These contain only authored fictional conversation and memory.
            if key in payload["inputs"]:
                payload["inputs"][key] = event.get("content_evidence", {}).get(
                    f"extraction_{key}", payload["inputs"][key]
                )
    if previous := payload.get("native_write", {}).get("previous"):
        data["previousEventId"] = previous["event_id"]
    if payload["kind"] == "mutation" and payload.get("extraction_event_id"):
        data["operation_event_id"] = payload["extraction_event_id"]
    return data


def meter(root: Path) -> list[dict[str, Any]]:
    """Export public token totals without private dispatch requests or IDs."""
    sql = (
        Path(__file__).resolve().parents[2]
        / "crates/memscope-core/src/overview/usd_reference.sql"
    )
    usd = {
        model: [Decimal(rate) for rate in rates]
        for model, *rates in re.findall(
            r"\('([^']+)', ([\d.]+), ([\d.]+), ([\d.]+)\)", sql.read_text()
        )
    }

    def price(tokens: list[int], rates: list[Decimal] | None) -> str | None:
        if rates is None:
            return None
        return format(
            sum(n * rate for n, rate in zip(tokens, rates, strict=True))
            / Decimal(1_000_000),
            "f",
        )

    measured = []
    for path in sorted(root.rglob("*.receipt.json")):
        receipt = read(path)
        if receipt.get("provider") != "codex":
            continue
        counts = receipt.get("tokens")
        terminal = receipt["outcome"] != "pending"
        complete = (
            terminal
            and counts is not None
            and counts.get("cached_input") is not None
        )
        tokens = (
            [int(counts[key]) for key in ("input", "cached_input", "output")]
            if complete
            else [0, 0, 0]
        )
        uncached = [tokens[0] - tokens[1], tokens[1], tokens[2]]
        credit_rates = receipt.get("rates")
        prices = (
            [
                Decimal(credit_rates[key])
                for key in ("input", "cached_input", "output")
            ]
            if complete and credit_rates
            else None
        )
        subject = receipt["subject"]
        finding = None
        if subject["kind"] == "recheck":
            folder = path.parent.parent
            application = read(folder / "target/receipt.json")
            if application["application_id"] != subject["application_id"]:
                raise ValueError("The recheck usage does not match its repair")
            finding = read(folder / "finding.json")["id"]
        measured.append(
            {
                "at": path.stat().st_mtime,
                "analyst": subject["kind"] == "investigation",
                "recheck": finding,
                "tokens": tokens if complete else None,
                "elapsed": int(receipt["elapsed_ms"]) if terminal else 0,
                "credits": price(uncached, prices),
                "usd": price(uncached, usd.get(receipt["model"]))
                if complete and receipt["speed"] == "standard"
                else None,
            }
        )
    return measured


def recorded_retry(
    root: Path, through: str
) -> tuple[dict[str, Any] | None, str | None]:
    """Export a completed retry only when the running Target recorded one."""
    paths = list(root.glob("retry_*/retry.json"))
    if not paths:
        return None, None
    (path,) = paths
    retry = read(path)
    execution = read(path.with_name("execution.json"))
    binding = read(path.with_name("retry-origin.json"))
    run = retry["run"]
    question = task_payload({"observation": {"payload": run["start"]}})[
        "question"
    ]
    output = run["result"]["output"]
    if not isinstance(output, str) or not output:
        raise ValueError("The application did not answer the retry")
    events = [
        clean_event(row)
        for row in sorted(
            retry["events"], key=lambda event: int(event["position"])
        )
    ]
    for event in events:
        event["position"] = str(int(through) + int(event["position"]))
    return {
        "id": binding["original"],
        "events": events,
        "html": render_answer(output),
        "readyMs": round(execution["ready_ns"] / 1_000_000),
        "elapsedMs": round(execution["elapsed_ns"] / 1_000_000),
    }, question


def packaged(root: Path, scenario: dict[str, Any]) -> dict[str, Any]:
    """Build a portable timeline from transcript, Journal and review receipts."""
    case = root / "case"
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
        for line in (case / "conversation.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    authored = [
        (session["id"], turn["text"])
        for session in scenario["sessions"]
        for turn in session["turns"]
    ]
    if [(v["session"], v["text"]) for v in transcript[::2]][
        : len(authored)
    ] != authored:
        raise ValueError(
            "The run does not match the installed fictional scenario"
        )

    check_records = {
        artifact["result"]["check_id"]: artifact
        for path in case.glob("write-*.json")
        if (artifact := read(path)).get("result")
    }
    findings: list[dict[str, Any]] = []
    for folder in sorted(case.glob("finding-*")):
        entry = read(folder / "finding.json")
        explanation = check_records[entry["check_id"]]["verification"][
            "publication"
        ]
        observed = read(folder / "visibility.json")["finding_read_at"]
        verification = folder / "pair/verification.json"
        publication = folder / "pair/publication.json"
        outcome = read(verification)["verification"]
        proposal = folder / "proposal-1.json"
        value: dict[str, Any] = {
            "entry": entry,
            "explanation": explanation,
            "seen": time_of(observed),
            "ready": (publication if publication.exists() else verification)
            .stat()
            .st_mtime,
            "proposal": read(proposal),
            "proposed": proposal.stat().st_mtime,
            "reviewed": (folder / "task-review-1.json").stat().st_mtime,
            "admitted": (folder / "pair/admission.json").stat().st_mtime,
            "captured": max(
                path.stat().st_mtime
                for path in folder.glob("pair/*/journal.json")
            ),
            "comparison": read(publication) if publication.exists() else None,
            "stops": outcome.get("stops", []),
        }
        recheck = folder / "target/recheck.json"
        if recheck.exists():
            value["recheck"] = read(recheck)
            application = folder / "target/application.json"
            # Core stores the approval time, at second precision, plus its
            # 600-second lifetime in this receipt.
            approved_at = int(read(application)["expires_at"]) - 600
            value["repairTiming"] = {
                name: round((path.stat().st_mtime - approved_at) * 1000)
                for name, path in (
                    ("commitMs", application),
                    ("recheckStartMs", folder / "target/recheck-plan.json"),
                    ("verifiedMs", recheck),
                )
            }
        findings.append(value)

    retry, retry_question = recorded_retry(root, source["through"])
    versions = {
        (event["source_id"], event["observation"]["event_id"]): event.get(
            "observed_version_id"
        )
        for event in events
    }
    turns = []
    for user, reply in zip(transcript[::2], transcript[1::2], strict=True):
        if user["role"] != "user" or reply["role"] not in ("assistant", "held"):
            raise ValueError(
                "Expected alternating operator inputs and application outcomes"
            )
        start = starts[user["session"], user["text"]]
        result = ends[start["observation"]["run_id"]]
        turn = {
            "prompt": user["text"],
            "input": start["position"],
            "result": result["position"],
        }
        if reply["role"] == "assistant":
            if result["observation"]["payload"]["output"] != reply["text"]:
                raise ValueError("Transcript and Journal outputs do not match")
            turn["html"] = render_answer(reply["text"])
        else:
            request_id = task_payload(start)["request_id"]
            hold = read(case / "origin/tasks" / request_id / "held.json")
            if not hold:
                raise ValueError(
                    "The transcript pause does not have a protection receipt"
                )
            recalled = {
                version
                for event in events
                if event["observation"]["run_id"]
                == start["observation"]["run_id"]
                for version in event.get("recall_versions", [])
                if version is not None
            }
            turn["hold"] = {
                "id": request_id,
                "reason": reply["text"],
                "findings": [],
            }
            verified = []
            for finding in findings:
                entry = finding["entry"]
                subject = entry["subject"]
                version = versions.get(
                    (subject["source_id"], subject["event_id"])
                )
                if version in recalled:
                    turn["hold"]["findings"].append(entry["id"])
                    if finding.get("recheck", {}).get("state") == "verified":
                        verified.append(entry["id"])
            if (
                retry
                and user["text"] == retry_question
                and request_id == retry["id"]
                and len(verified) == 1
            ):
                turn["hold"]["canRetry"] = True
        turns.append(turn)

    if retry and not any(
        turn.get("hold", {}).get("canRetry") for turn in turns
    ):
        raise ValueError(
            "Could not bind the captured retry to its verified Finding"
        )

    return {
        "events": [clean_event(event) for event in events],
        "turns": turns,
        "findings": sorted(findings, key=lambda record: record["seen"]),
        "checks": [artifact["result"] for artifact in check_records.values()],
        "approvals": read(case / "approvals.json")["checks"],
        "usage": meter(root),
        "retry": retry,
    }


def main() -> None:
    """Export one opted-in recording to the frontend fixture directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    scenario_path = (
        Path(__file__).resolve().parents[1]
        / "scenarios"
        / SCENARIOS[args.scenario]
    )
    fixture = packaged(args.run.resolve(), read(scenario_path))
    args.output.write_text(
        json.dumps(fixture, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

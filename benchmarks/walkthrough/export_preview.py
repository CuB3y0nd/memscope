"""Package the public evidence from one completed fictional REPLAY run."""

import argparse
import json
import re
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from memscope.capture.evidence.content import FrozenContent

from benchmarks.walkthrough.desk import render_answer
from benchmarks.walkthrough.retry import VersionFinding, held_questions
from benchmarks.walkthrough.traffic import sources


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


def original_predecessor(
    event: dict[str, Any], events: list[dict[str, Any]]
) -> str | None:
    """Keep a direct link only when the archive contains its native evidence."""
    payload = event["observation"]["payload"]
    receipt = payload["native_write"]
    previous = receipt["previous"]
    candidates = [
        row
        for row in events
        if row["source_id"] == event["source_id"]
        and row["observation"]["payload"].get("native_id")
        == payload["native_id"]
    ]
    prior = next(
        (
            row
            for row in candidates
            if row["observation"]["event_id"] == previous["event_id"]
        ),
        None,
    )
    if prior is None or not prior.get("observed_version_id"):
        return None
    old = prior["observation"]["payload"]
    old_receipt = old.get("native_write", {})
    scope = (receipt["native_scope"], receipt["scope_lifecycle"])
    if (
        (old_receipt.get("native_scope"), old_receipt.get("scope_lifecycle"))
        != scope
        or old_receipt.get("position") != previous["position"]
        or old.get("text") != previous["text"]
    ):
        return None
    first, last = sorted((int(prior["position"]), int(event["position"])))
    for row in candidates:
        other = row["observation"]["payload"]
        native = other.get("native_write")
        if (
            other.get("change") == "delete"
            and first < int(row["position"]) < last
        ):
            return None
        if native and int(previous["position"]) < int(native["position"]) < int(
            receipt["position"]
        ):
            return None
    return str(previous["event_id"])


def clean_event(
    event: dict[str, Any],
    events: list[dict[str, Any]],
    attachments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Export the original observation and complete recorded attachments."""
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
    data["observation"] = deepcopy(data["observation"])
    payload = data["observation"]["payload"]
    event_id = data["observation"]["event_id"]
    summaries = []
    parts = {}
    for field, captured in event.get("content_evidence", {}).items():
        if captured["status"] != "available" or not captured["text"]:
            continue
        body = captured["text"].encode()
        content = FrozenContent(body, complete=True)
        chunks = [
            json.loads(packet)["contents"][0]["text"]
            for packet in content.packets(event_id, field)
        ]
        summaries.append(
            {
                "field": field,
                "status": "available",
                "byte_length": str(len(body)),
                "chunks": len(chunks),
                "received": len(chunks),
            }
        )
        parts[field] = chunks
    if summaries:
        data["contents"] = summaries
        attachments.append(
            {
                "source_id": data["source_id"],
                "event_id": event_id,
                "parts": parts,
            }
        )
    if payload.get("native_write", {}).get("previous"):
        if previous := original_predecessor(event, events):
            data["previousEventId"] = previous
        else:
            data["unverifiedPredecessor"] = True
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
    path: Path, attachments: list[dict[str, Any]]
) -> tuple[dict[str, Any], str]:
    """Export a completed retry only when the running Target recorded one."""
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
        clean_event(row, retry["events"], attachments)
        for row in sorted(
            retry["events"], key=lambda event: int(event["position"])
        )
    ]
    return {
        "id": binding["original"],
        **(
            {"comparison": binding["comparison"]}
            if "comparison" in binding
            else {}
        ),
        "events": events,
        "html": render_answer(output),
        "readyMs": round(execution["ready_ns"] / 1_000_000),
        "elapsedMs": round(execution["elapsed_ns"] / 1_000_000),
    }, question


def _attempt_pair(folder: Path, execution: int) -> Path:
    return (
        folder if execution == 1 else folder / f"execution-{execution}"
    ) / "pair"


def verify_answer_annotations(folder: Path, attempt: dict[str, Any]) -> None:
    """Match each published annotation to its own executed independent review."""
    trace = (attempt.get("evidence") or {}).get("answer_trace")
    if not trace:
        return
    pair = _attempt_pair(folder, attempt["execution"])
    for copy, arm in (("original", "control"), ("corrected", "treatment")):
        answer = trace[copy]
        annotation = answer.get("review")
        if annotation is None:
            continue
        report = read(pair / "verification.json")
        receipt = read(pair / arm / "behavior-review.json")
        bound = report["verification"][arm]["behavior"]
        proof = receipt["verification"]
        selected = proof.get("answer_gap") or {}
        if (
            report["experiment_id"] != attempt["experiment"]
            or receipt["result"]["check_id"] != bound["check_id"]
            or receipt["result"]["outcome"] != "violated"
            or proof["decisions"][0]["holds"] is not False
            or annotation
            != {field: selected.get(field) for field in ("kind", "excerpt")}
            or any(
                memory.get("shared_excerpt") is not None
                and memory["shared_excerpt"] != selected.get("input_cue")
                for memory in answer["submitted"]
            )
        ):
            raise ValueError(
                "Annotation does not match its independent answer review"
            )


def recorded_finding(
    folder: Path,
    checks: dict[str, Any],
    finalized: dict[str, Any],
    finished_at: float | None,
    attempts: dict[str, Any],
    transitions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Keep the published Finding even when its investigation stopped early."""
    entry = read(folder / "finding.json")
    explanation = checks[entry["check_id"]]["verification"]["publication"]
    observed = read(folder / "visibility.json")["finding_read_at"]
    revisions = sorted(folder.glob("execution-*"))
    execution = revisions[-1] if revisions else folder
    verification = execution / "pair/verification.json"
    publication = execution / "pair/publication.json"
    comparison = execution / "comparison.json"
    outcome = (
        (read(verification)["verification"] or {})
        if verification.exists()
        else {}
    )
    progress = finalized.get(entry["id"]) or {}
    stops = progress.get("reasons", outcome.get("stops", []))
    ready = next(
        (
            path.stat().st_mtime
            for path in (
                publication,
                verification,
                execution / "failure.json",
                folder / "failure.json",
            )
            if path.exists()
        ),
        finished_at,
    )
    if ready is None or (not publication.exists() and not stops):
        raise ValueError("The Finding has no recorded terminal outcome")

    candidates = sorted(folder.glob("proposal-*.json"))
    if execution != folder:
        candidates.extend(sorted(execution.glob("proposal-*.json")))
    if comparison.exists():
        accepted = read(comparison)["proposal"]
        candidates = [path for path in candidates if read(path) == accepted]
        if not candidates:
            raise ValueError("No recorded proposal matches the tested edit")
    proposal = candidates[-1] if candidates else None
    reviews = sorted(folder.glob("task-review-*.json"))
    admitted = next(
        (
            run
            for run in reversed([folder, *revisions])
            if (run / "pair/admission.json").is_file()
        ),
        None,
    )
    value: dict[str, Any] = {
        "entry": entry,
        "explanation": explanation,
        "seen": time_of(observed),
        "ready": ready,
        "proposal": read(proposal) if proposal else None,
        "comparison": read(publication) if publication.exists() else None,
        "stops": stops,
    }
    if transitions and (
        transition := transitions.get("/".join(_finding_reference(entry)))
    ):
        value["transition"] = transition
    if records := attempts.get(entry["id"]):
        history = []
        for record in records:
            verify_answer_annotations(folder, record)
            pair = _attempt_pair(folder, record["execution"])
            receipt = pair / "verification.json"
            if receipt.exists():
                if read(receipt)["experiment_id"] != record["experiment"]:
                    raise ValueError(
                        "The attempt does not match its recorded receipt"
                    )
                published = pair / "publication.json"
                if published.exists():
                    if (
                        read(published)["reference"]["id"]
                        != record["experiment"]
                    ):
                        raise ValueError(
                            "The comparison does not match its recorded attempt"
                        )
                    receipt = published
                record = record | {"settled": receipt.stat().st_mtime}
            history.append(record)
        value["repair_attempts"] = history
    if proposal:
        value["proposed"] = proposal.stat().st_mtime
    if admitted is not None:
        if reviews:
            admission = admitted / "pair/admission.json"
            value["reviewed"] = reviews[-1].stat().st_mtime
            value["admitted"] = admission.stat().st_mtime
        capture = max(
            (
                path.stat().st_mtime
                for path in admitted.glob("pair/*/journal.json")
            ),
            default=None,
        )
        if capture is not None:
            value["captured"] = capture
    recheck = execution / "target/recheck.json"
    if recheck.exists():
        value["recheck"] = read(recheck)
        application = execution / "target/application.json"
        approved_at = int(read(application)["expires_at"]) - 600
        value["repairTiming"] = {
            name: round((path.stat().st_mtime - approved_at) * 1000)
            for name, path in (
                ("commitMs", application),
                ("recheckStartMs", execution / "target/recheck-plan.json"),
                ("verifiedMs", recheck),
            )
        }
    return value


def _finding_reference(entry: dict[str, Any]) -> tuple[str, str]:
    """Return the exact published revision named by a receipt."""
    return entry["id"], entry["revision"]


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
    captured = [(turn["session"], turn["text"]) for turn in transcript[::2]]
    if captured[: len(authored)] != authored or (
        scenario.get("follow_up") is None and captured != authored
    ):
        raise ValueError(
            "The run does not match the installed fictional scenario"
        )

    check_records = {}
    check_jobs = {}
    for path in case.glob("write-*.json"):
        artifact = read(path)
        if result := artifact.get("result"):
            check_id = result["check_id"]
            check_records[check_id] = artifact
            check_jobs[check_id] = path.stem.removeprefix("write-")
    completion = case / "findings.json"
    finalized = (
        {
            row["id"]: row["investigation"]
            for row in read(completion)["findings"]
        }
        if completion.exists()
        else {}
    )
    finished_at = completion.stat().st_mtime if completion.exists() else None
    attempts_path = case / "finding-attempts.json"
    attempts = read(attempts_path) if attempts_path.exists() else {}
    transitions_path = case / "finding-transitions.json"
    transitions = read(transitions_path) if transitions_path.exists() else {}
    findings = [
        recorded_finding(
            folder, check_records, finalized, finished_at, attempts, transitions
        )
        for folder in sorted(case.glob("finding-*"))
        if folder.is_dir()
    ]
    by_event = {
        (row["source_id"], row["observation"]["event_id"]): row
        for row in events
    }
    finding_refs = {
        _finding_reference(finding["entry"]) for finding in findings
    }
    published = []
    for finding in findings:
        entry = finding["entry"]
        subject = entry["subject"]
        row = by_event.get((subject["source_id"], subject["event_id"]))
        if row is not None and (
            version := VersionFinding.for_write(entry, row)
        ):
            published.append(version)
    paused = held_questions(case, tuple(published))

    attachments: list[dict[str, Any]] = []
    retries = {}
    for path in sorted(root.glob("retry_*/retry.json")):
        retry, question = recorded_retry(path, attachments)
        if retry["id"] in retries:
            raise ValueError(
                "The archive contains two retries for the same request"
            )
        retries[retry["id"]] = (retry, question)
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
            hold = paused.get(request_id)
            if (
                hold is None
                or hold.frame["request_id"] != request_id
                or hold.frame["question"] != user["text"]
                or reply["request_id"] != request_id
            ):
                raise ValueError(
                    "The transcript pause does not match its protection receipt"
                )
            turn["hold"] = {
                "id": request_id,
                "reason": reply["text"],
                "findings": [
                    identity
                    for identity, revision in hold.findings
                    if (identity, revision) in finding_refs
                ],
            }
            required = set(hold.findings)
            verified = []
            if hold.retryable and request_id in retries:
                comparison = retries[request_id][0].get("comparison")
                for finding in findings:
                    if finding.get("recheck", {}).get("state") != "verified":
                        continue
                    report = finding["comparison"]
                    if comparison and report["reference"]["id"] != comparison:
                        continue
                    proposal = finding.get("proposal") or {}
                    covered = {
                        _finding_reference(edit["finding"])
                        for edit in proposal.get("related_edits", [])
                    }
                    recovery = report["recovery"]
                    if (
                        recovery["original_memory"]
                        != recovery["replacement_memory"]
                    ):
                        covered.add(_finding_reference(finding["entry"]))
                    if required and required <= covered:
                        verified.append(finding["entry"]["id"])
            if (
                request_id in retries
                and user["text"] == retries[request_id][1]
                and len(verified) == 1
            ):
                turn["hold"]["canRetry"] = True
        turns.append(turn)

    ready = {
        turn["hold"]["id"]
        for turn in turns
        if turn.get("hold", {}).get("canRetry")
    }
    if ready != retries.keys():
        raise ValueError(
            "Could not bind the captured retry to its verified Finding"
        )

    return {
        "events": [clean_event(event, events, attachments) for event in events],
        "attachments": attachments,
        "turns": turns,
        "findings": sorted(findings, key=lambda record: record["seen"]),
        "check_jobs": check_jobs,
        "checks": sorted(
            (artifact["result"] for artifact in check_records.values()),
            key=lambda result: (
                int(result["through"]),
                time_of(result["checked_at"]),
            ),
        ),
        "triggers": read(case / "triggers.json"),
        "usage": meter(root),
        "retries": [retry for retry, _ in retries.values()],
    }


def main() -> None:
    """Export one opted-in recording to the frontend fixture directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    scenarios = sources()
    parser.add_argument("scenario", choices=scenarios)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fixture = packaged(
        args.run.resolve(), scenarios[args.scenario].scenario.model_dump()
    )
    args.output.write_text(
        json.dumps(fixture, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

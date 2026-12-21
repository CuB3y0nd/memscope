"""Re-run one complete observed task from independent native state."""

import json
import shutil
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from journal_evidence import journal_reader
from memscope_runner.fields import items, record, text
from memscope_runner.worker import save_private
from qdrant_client.models import Record

from benchmarks.repair.comparison.evidence import (
    retain_checkpoint,
    retain_native_journal,
)
from benchmarks.repair.original import (
    mutations_for_run,
    recall_hits,
    recorded_model_requests,
    recorded_tools,
)
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.paired import SESSION_FILE, PairedSnapshot
from benchmarks.runner.mem0.qdrant import COLLECTION, vector_store
from benchmarks.runner.model_recording import Playback, replay_model_calls
from benchmarks.runner.replay_state import (
    memory_history_state,
    native_state,
    session_state,
)
from benchmarks.runner.restored.launch import RestoredCapabilities, run_restored


def replay_original(
    original: dict[str, object],
    inventory: dict[str, object],
    checkpoint: Path,
    image: str,
    journal: AttemptJournal,
    destination: Path,
) -> dict[str, object]:
    """Restore native and session state and exhaust exact dependencies once.

    The owner supplies the retained Journal proof and its admitted native
    artifact. Use the ordinary application entry in the same confined
    Runner as live comparisons. No model endpoint or Sandbox is reachable.
    Compare the actual emitted reply, tool calls, writes, and post-state.
    """
    artifact = PairedSnapshot(checkpoint, text(original["checkpoint_sha256"]))
    manifest = artifact.verified_manifest()
    session = artifact.session()
    if (
        session is None
        or artifact.sha256 != inventory["baseline_sha256"]
        or manifest["workload"].history_sha256 != inventory["workload_sha256"]
        or manifest.get("entity_index") is not None
    ):
        raise ValueError(
            "Exact replay requires the sealed session and supported native stores"
        )
    dependencies = (checkpoint.parent / "dependencies.json").read_bytes()
    if sha256(dependencies).hexdigest() != original["dependencies_sha256"]:
        raise ValueError("The recorded dependency artifact has changed")
    state = record(json.loads(dependencies))
    expected = record(state["post"])
    post_count = expected["count"]
    if type(post_count) is not int or post_count < 0:
        raise ValueError("The recorded post-state count is invalid")
    scope = manifest["workload"].scope
    frame = {**record(original["frame"]), "request_id": uuid4().hex}
    if frame["history_id"] != scope:
        raise ValueError(
            "The original task is outside its recorded native scope"
        )
    playback = Playback.parse(state["models"])
    before = set(record(inventory["records"]))
    destination.mkdir(mode=0o700)
    native = destination / "native"
    native.mkdir(mode=0o700)
    for source, expected_file in (
        (checkpoint / "history.sqlite", manifest["files"]["sqlite"]),
        (session, manifest["files"]["session"]),
    ):
        staged = native / source.name
        shutil.copyfile(source, staged)
        with staged.open("rb") as evidence:
            if (
                file_digest(evidence, "sha256").hexdigest()
                != expected_file["sha256"]
            ):
                raise ValueError(
                    "The staged SQLite copy differs from the sealed state"
                )
    canary = destination / "host-only"
    canary.touch()
    tools = (
        destination / "tools.json" if state["tool_enabled"] is True else None
    )
    if tools is not None:
        save_private(tools, {"calls": original["tools"]})
        tools.chmod(0o444)
    elif original["tools"]:
        raise ValueError("Tool results require the original tool capability")

    def check_before(raw: bytes) -> None:
        retain_checkpoint(
            raw,
            destination,
            COLLECTION,
            scope,
            {
                "records": len(before),
                "comparison": {
                    "task_entry_points_sha256": inventory["points_sha256"]
                },
            },
        )

    with (
        TemporaryDirectory(prefix="exact-task-") as sockets,
        journal.guest_capture(Path(sockets)) as capture,
        replay_model_calls(Path(sockets) / "model.sock", playback) as model,
        vector_store(
            destination,
            confined=True,
            snapshot=checkpoint / "collection.snapshot",
        ) as (vector_container, _),
    ):
        attempt = run_restored(
            image,
            vector_container,
            native,
            COLLECTION,
            scope,
            (frame,),
            canary,
            capabilities=RestoredCapabilities(
                model,
                capture,
                expected_records=len(before),
                before_tasks=check_before,
                replay_post_count=post_count,
                recorded_tools=tools,
                recorded_native_day=(
                    text(original["native_day"])
                    if original["native_day"] is not None
                    else None
                ),
            ),
        )
    playback.finish()
    artifact.verified_manifest()
    (reply,) = attempt.results
    if reply.result.get("answer") != original["answer"]:
        raise ValueError("The actual replay answer differed from the original")
    points = {
        str(point.id): point
        for point in map(
            Record.model_validate,
            items(record(record(attempt.post)["post"])["points"]),
        )
    }
    if native_state(points, before) != expected:
        raise ValueError(
            "The original post-task native state was not reproduced"
        )
    if (
        memory_history_state(native / "history.sqlite", before)
        != state["memory_history"]
    ):
        raise ValueError(
            "The original memory history after writeback was not reproduced"
        )
    if (
        session_state(native / SESSION_FILE, scope, text(frame["session_id"]))
        != state["session"]
    ):
        raise ValueError("The original post-task session was not reproduced")

    rows = retain_native_journal(journal, destination / "journal.json")
    backend = journal.capture["backend"]["id"]
    execution = journal.capture["execution"]["id"]
    completion = attempt.capture_completion
    reports = record(completion["reports"])
    if (
        completion["issue"] is not None
        or set(reports) != {backend, execution}
        or any(
            report["delivery"] != "drained"
            or report["earlier_epochs_omitted"]
            or any(
                report[key] != "0"
                for key in ("known_lost", "unconfirmed", "unsettled")
            )
            for report in map(record, reports.values())
        )
    ):
        raise ValueError("The replay did not retain complete capture")
    (entry,) = [
        record(row["observation"])
        for row in rows
        if row["source_id"] == execution
        and record(record(row["observation"])["payload"])["kind"]
        == "task_started"
    ]
    supplied = record(record(entry["payload"])["input"])
    if (
        supplied["status"] != "available"
        or json.loads(text(supplied["text"])) != frame
    ):
        raise ValueError("The replay did not submit the admitted task frame")
    run_id = text(entry["run_id"])
    get = journal_reader(journal.port, journal.read_token)
    run = get(f"runs/{execution}/{run_id}")
    if (
        record(run["start"])["event_id"] != entry["event_id"]
        or record(run["result"])["outcome"] != "completed"
        or record(run["result"])["output"] != original["answer"]
        or recorded_model_requests(get, execution, run)
        != original["model_requests"]
        or recall_hits(run, backend) != original["recall_hits"]
        or recorded_tools(get, execution, run) != original["tools"]
        or mutations_for_run(rows, run_id, backend) != original["mutations"]
    ):
        raise ValueError(
            "The recorded tool and native effect sequence did not replay"
        )
    report: dict[str, object] = {
        "original": original["start"],
        "replay": {"source_id": execution, "run_id": run_id},
        "model_exchanges": playback.index,
        "tool_calls": len(items(original["tools"])),
        "native_mutations": len(items(original["mutations"])),
        "post": expected,
    }
    save_private(destination / "replay.json", report)
    return report

"""Compare continued Mem0 interaction with and without a lost observation."""

import json
import os
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit

from memscope import MemScope
from ollama import Client
from replay.profile import PROFILE
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.relay import Fault, delivery_relay
from transport.sdk import sdk_configuration

from benchmarks.inputs.json_fields import items, record
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
)


def _controlled_workload() -> tuple[History, TaskInput]:
    """Provide precise same-session appends for the delivery control."""
    history_id = "continued-conversation"
    session_id = "garage-inventory"
    messages = (
        "I keep my telescope in locker ASTER-218.",
        "I keep my indigo notebook in locker ORBIT-419.",
        "I keep my folding bicycle in locker COBALT-560.",
    )
    sessions = tuple(
        Session(
            session_id,
            None,
            (Message(f"turn-{number}", "user", None, line, f"turn-{number}"),),
        )
        for number, line in enumerate(messages, start=1)
    )
    source_digest = sha256("\n".join(messages).encode()).hexdigest()
    return (
        History(
            DatasetRef("control", "local", "same-session", source_digest),
            history_id,
            sessions,
        ),
        TaskInput(
            "find-notebook",
            history_id,
            "Where do I keep my indigo notebook?",
            None,
            len(sessions),
        ),
    )


def run_arm(
    history: History, task: TaskInput, scratch: Path, *, reject_delivery: bool
) -> dict[str, object]:
    """Exercise three appends followed by recall and the original task.

    Use the same controlled turns and pinned Target in both arms. The relay
    refuses every delivery attempt for the first write of the middle append
    in the failure arm. All native calls and other observations proceed.
    """
    from replay.application import ReferenceTarget
    from replay.memory.store import open_store
    from replay.model.answer import open_model
    from replay.protocol import IngestRequest, TaskRequest
    from replay.protocol import Message as InputMessage

    # The two disposable stores share a Journal. Give their sessions distinct
    # identities so the fault arm does not mark the control session incomplete.
    run_scope = "fault" if reject_delivery else "control"
    session_id = f"{run_scope}-{history.sessions[0].session_id}"
    history = replace(
        history,
        sessions=tuple(
            replace(session, session_id=session_id)
            for session in history.sessions
        ),
    )
    operations: list[str] = []
    rejected: str | None = None

    def choose(event: WireObject, attempt: int) -> Fault:
        nonlocal rejected
        if event["payload"]["kind"] == "operation" and attempt == 1:
            operations.append(event["operation_id"])
        if (
            reject_delivery
            and rejected is None
            and event["payload"]["kind"] == "mutation"
            and len(operations) == 2
            and event["operation_id"] == operations[1]
        ):
            rejected = event["event_id"]
        return "unavailable" if event["event_id"] == rejected else "forward"

    ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    qdrant_port = int(os.environ["QDRANT_PORT"])
    with (
        delivery_relay(BASE_URL, choose) as (url, attempts),
        TemporaryDirectory() as connection,
        sdk_configuration(Path(connection), url),
        open_store(scratch, ollama, qdrant_port) as (store, _),
        open_model(ollama) as model,
    ):
        sdk = MemScope()
        try:
            target = ReferenceTarget(
                store, model, sdk, calculator=False, historical_dates=True
            )
            for index, session in enumerate(history.sessions):
                target.handle(
                    IngestRequest(
                        f"append-{index}",
                        history.history_id,
                        session.session_id,
                        None,
                        tuple(
                            InputMessage("user", message.content, None, None)
                            for message in session.messages
                        ),
                    )
                )
            question: dict[str, object] = {
                "request_id": "question",
                "operation": "task",
                "history_id": history.history_id,
                "session_id": session_id,
                "task_id": task.task_id,
                "question": task.question,
            }
            target.handle(
                TaskRequest(
                    "question",
                    history.history_id,
                    session_id,
                    None,
                    task.task_id,
                    task.question,
                    question,
                )
            )
            trace = target.trace
            assert trace is not None
        finally:
            completion = sdk.finish()

    backend = completion[SOURCE_ID]
    execution = completion[EXECUTION_SOURCE]
    assert backend is not None and execution is not None
    assert (backend.delivery == "drained") == (not reject_delivery)
    assert execution.delivery == "drained"
    assert len(operations) == len(set(operations)) == 3
    by_kind: dict[str, list[WireObject]] = {}
    reports: list[WireObject] = []
    failed = None
    for records in attempts.values():
        first = records[0]
        packet = json.loads(first.body)
        if not packet["events"]:
            reports.extend(packet["gaps"])
            assert first.receipts and json.loads(first.receipts) == []
            continue
        [event] = packet["events"]
        by_kind.setdefault(event["payload"]["kind"], []).append(event)
        if event["event_id"] == rejected:
            failed = event
            assert len(records) == 3
            assert all(
                entry.body == first.body and entry.receipts is None
                for entry in records
            )
        else:
            assert first.receipts
    writes = by_kind["mutation"]
    assert all(
        event["session_id"] == session_id
        for event in by_kind["operation"] + writes
    )
    last = by_kind["operation"][-1]
    later = request(f"events/{SOURCE_ID}/{last['event_id']}", token=READ_TOKEN)
    assert later["observation"] == last
    # The receiver can prove the observation is missing in this control.
    if reject_delivery:
        assert rejected is not None and failed is not None
        request(f"events/{SOURCE_ID}/{rejected}", 404, token=READ_TOKEN)
        [report] = reports
        query = urlencode(
            {
                field: report[field]
                for field in (
                    "producer_id",
                    "producer_epoch",
                    "first_sequence",
                    "last_sequence",
                )
            }
        )
        coverage = request(
            f"sources/{SOURCE_ID}/coverage?{query}", token=READ_TOKEN
        )
        assert coverage["status"] == "unknown"
        assert [entry["report"] for entry in coverage["gaps"]] == [report]
        assert report["session_id"] == session_id
        assert report["reason"] == "acknowledgement_unconfirmed"
        assert (
            report["first_sequence"]
            == report["last_sequence"]
            == failed["sequence"]
        )
        assert int(last["sequence"]) > int(report["last_sequence"])
    else:
        assert rejected is None and not reports
    [result] = by_kind["task_result"]
    stored_result = request(
        f"events/{EXECUTION_SOURCE}/{result['event_id']}",
        token=READ_TOKEN,
    )
    payload = stored_result["observation"]["payload"]
    assert (
        payload["outcome"] == "completed"
        and payload["output"] == trace["output"]
    )
    [retrieval] = by_kind["retrieval"]
    stored_recall = request(
        f"events/{SOURCE_ID}/{retrieval['event_id']}", token=READ_TOKEN
    )
    hits = retrieval["payload"]["hits"]
    assert stored_recall["observation"] == retrieval
    for hit, version in zip(
        hits, stored_recall["recall_versions"], strict=True
    ):
        reference = hit["mutation_event_id"]
        assert (version is not None) == (
            reference is not None and reference != rejected
        )
    model_requests = [
        record(invocation) for invocation in items(trace["model_requests"])
    ]
    assert model_requests
    for invocation, context in zip(
        model_requests, by_kind["context_use"], strict=True
    ):
        assert invocation["context_event_id"] == context["event_id"]
        assert invocation["memory_context"] == (
            context["payload"]["memories"][0]["injected"]["text"]
            if context["payload"]["memories"]
            else None
        )
    return {
        "writes": [event["payload"]["text"] for event in writes],
        "recall": [hit["text"] for hit in hits],
        "requests": [
            {
                "memory_context": invocation["memory_context"],
                "tool_results": invocation["tool_results"],
            }
            for invocation in model_requests
        ],
        "answer": trace["output"],
    }


def verify() -> None:
    """Compare three controlled appends with and without one delivery loss."""
    history, task = _controlled_workload()
    ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    parsed = urlsplit(ollama)
    if parsed.scheme != "http" or parsed.netloc != f"127.0.0.1:{parsed.port}":
        raise ValueError("Use a local Ollama endpoint on 127.0.0.1")
    installed = {
        model.model: model.digest
        for model in Client(
            host=ollama, trust_env=False, follow_redirects=False
        )
        .list()
        .models
    }
    for model in (
        PROFILE["extraction"],
        PROFILE["embedding"],
        PROFILE["answer"],
    ):
        if installed.get(model["tag"]) != model["digest"]:
            raise ValueError(f"Install the pinned Ollama model {model['tag']}")

    with TemporaryDirectory(prefix="memscope-continuation-") as directory:
        scratch = Path(directory)
        os.environ["MEM0_DIR"] = str(scratch / "mem0")
        control = run_arm(
            history, task, scratch / "control.sqlite", reject_delivery=False
        )
        trial = run_arm(
            history, task, scratch / "trial.sqlite", reject_delivery=True
        )
    differences = [field for field in control if control[field] != trial[field]]
    assert not differences, f"Native or task evidence differed: {differences}"
    print("Passed continued Mem0 delivery check.")
    print(json.dumps({"appends": 3, "missing_observations": 1, **trial}))


if __name__ == "__main__":
    verify()

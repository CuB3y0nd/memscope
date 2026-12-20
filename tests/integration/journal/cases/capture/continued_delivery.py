"""Compare continued Mem0 interaction with and without a lost observation."""

import asyncio
import json
import os
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import model_url
from memscope import MemScope
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.relay import Fault, delivery_relay
from transport.sdk import sdk_environment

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
    refuses every delivery attempt for the first confirmed write before the
    final append in the fault arm. Mem0 decides which adds produce writes.
    """
    from benchmark_agent.application import BenchmarkAgent
    from benchmark_agent.memory.store import open_store
    from benchmark_agent.model.client import answer_client
    from benchmark_agent.protocol import IngestRequest, TaskRequest
    from benchmark_agent.protocol import Message as InputMessage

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
    appends: list[object] = []
    rejected: str | None = None

    def choose(event: WireObject, attempt: int) -> Fault:
        nonlocal rejected
        payload = event["payload"]
        if payload["kind"] == "operation" and attempt == 1:
            operations.append(event["operation_id"])
        if (
            reject_delivery
            and rejected is None
            and payload["kind"] == "mutation"
            and payload["change"] == "write"
            and len(operations) < len(history.sessions)
            and event["operation_id"] in operations
        ):
            rejected = event["event_id"]
        return "unavailable" if event["event_id"] == rejected else "forward"

    base_url = model_url()
    qdrant_port = int(os.environ["QDRANT_PORT"])
    with (
        delivery_relay(BASE_URL, choose) as (url, attempts),
        sdk_environment(url),
        open_store(scratch, base_url, qdrant_port) as (store, _),
        asyncio.Runner() as runtime,
    ):
        model = answer_client(base_url)
        sdk = MemScope()
        assert sdk.wait_until_ready(3), sdk.issues
        try:
            target = BenchmarkAgent(
                store,
                model,
                sdk,
                scratch.with_suffix(".sessions.sqlite"),
                historical_dates=True,
            )
            for index, session in enumerate(history.sessions):
                returned = runtime.run(
                    target.handle(
                        IngestRequest(
                            f"append-{index}",
                            history.history_id,
                            session.session_id,
                            None,
                            tuple(
                                InputMessage(
                                    "user", message.content, None, None
                                )
                                for message in session.messages
                            ),
                        )
                    )
                )
                appends.append(returned["added"])
            question: dict[str, object] = {
                "request_id": "question",
                "operation": "task",
                "history_id": history.history_id,
                "session_id": session_id,
                "task_id": task.task_id,
                "question": task.question,
            }
            runtime.run(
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
            )
            trace = target.trace
            assert trace is not None
        finally:
            runtime.run(model.close())
            completion = sdk.finish()

    backend = completion[SOURCE_ID]
    execution = completion[EXECUTION_SOURCE]
    assert backend is not None and execution is not None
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
    assert (rejected is not None) == reject_delivery, (
        f"Expected one confirmed write before the final add for fault "
        f"injection. Native writes per add: {appends!r}. Observed "
        f"{len(operations)} extractions and {len(writes)} writes."
    )
    assert backend.delivery == ("incomplete" if reject_delivery else "drained")
    assert backend.known_lost == backend.unsettled == 0
    assert backend.unconfirmed == int(reject_delivery)
    assert execution.delivery == "drained"
    assert len(operations) == len(set(operations)) == len(history.sessions)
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
    assert all(hit["native_revision"] is None for hit in hits)
    assert stored_recall["recall_versions"] == [None] * len(hits)
    model_requests = [
        record(invocation) for invocation in items(trace["model_requests"])
    ]
    assert model_requests
    for invocation, context in zip(
        model_requests, by_kind["context_use"], strict=True
    ):
        assert invocation["context_event_id"] == context["event_id"]
        memory_texts = [
            fragment["injected"]["text"]
            for fragment in context["payload"]["memories"]
        ]
        assert invocation["memory_context"] == (
            "\n\n".join(memory_texts) or None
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
    base_url = model_url()
    verify_models(base_url)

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
    print(
        json.dumps(
            {
                "appends": len(history.sessions),
                "missing_observations": 1,
                **trial,
            }
        )
    )


if __name__ == "__main__":
    verify()

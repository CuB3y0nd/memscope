"""Exercise a partial supersession on two real Mem0 restores."""

import asyncio
import json
import re
from contextlib import closing, nullcontext
from datetime import date
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from benchmark_agent.application import BenchmarkAgent
from benchmark_agent.memory.store import Memory, connect_store, open_store
from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import LOCAL_MODEL_KEY, PROFILE
from benchmark_agent.protocol import parse_request
from memscope.configuration import RevisionScope
from memscope_runner.fields import items, record, text
from openai import AsyncOpenAI

from backends.mem0.suite.native.vector_order import (
    completed_positions,
    observe_receipts,
    point_versions,
)
from backends.mem0.suite.observations.model import FixedEmbeddingClient
from backends.mem0.suite.observations.observer import observe_target
from benchmarks.runner.mem0.paired import (
    WorkloadBinding,
    capture_pair,
    restore_pair,
)
from benchmarks.scenarios import Scenario, catalog

_SCOPE = "cedar-finance"
_APPROVED_RATE = re.compile(
    r"(?<=The approved Hosted Standard rate from January 1, 2026 is USD )"
    r"(\d+\.\d{3})(?=/min\.)"
)
_SIBLING = "Hosted Slim: USD 0.002/min."


def _add(store: Memory, session: str, memory: str) -> str:
    result = store.add(
        memory,
        user_id=_SCOPE,
        run_id=session,
        metadata={"history_id": _SCOPE},
        infer=False,
    )
    (row,) = result["results"]
    return text(row["id"])


def _replace(store: Memory, native_id: str, replacement: str) -> int:
    """Require a native completed write and independent point revision readback."""
    client = store.vector_store.client
    collection = store.vector_store.collection_name
    previous, _ = point_versions(client, collection, native_id)
    with observe_receipts(client, "upsert") as receipts:
        store.update(native_id, text=replacement)
    (committed,) = completed_positions(receipts)
    assert committed > previous
    assert point_versions(client, collection, native_id)[0] == committed
    assert record(store.get(native_id))["memory"] == replacement
    return committed


def _texts(store: Memory) -> dict[str, str]:
    rows = items(store.get_all(filters={"user_id": _SCOPE})["results"])
    return {text(row["id"]): text(row["memory"]) for row in map(record, rows)}


def _verify_captured_transition(
    store: Memory, scenario: Scenario, repair: str
) -> dict[str, object]:
    """Prove SDK links from real adjacent receipts and deny a gapped link."""
    baseline, notice, correction, _ = scenario.sessions
    first, scheduled, rollback, _ = scenario.native_writes.items()
    vector = store.vector_store
    params = vector.client.get_collection(vector.collection_name).config.params
    assert params.shard_number == params.replication_factor == 1
    scope = RevisionScope(vector.collection_name, str(uuid4()))
    with observe_target(store, execution=True, revision_scope=scope) as (
        sdk,
        captured,
    ):
        with sdk.task(input=first[0], session_id=baseline.id):
            native_id = _add(store, baseline.id, first[1].memory)
        with sdk.task(input=scheduled[0], session_id=notice.id):
            store.update(native_id, text=scheduled[1].memory)
        with sdk.task(input=rollback[0], session_id=correction.id):
            store.update(native_id, text=rollback[1].memory)
        # An independently submitted metadata mutation makes the old receipt
        # nonadjacent, even when the memory text read by Mem0 is identical.
        vector.client.set_payload(
            collection_name=vector.collection_name,
            payload={"separate_receipt": True},
            points=[native_id],
            wait=True,
        )
        with sdk.task(
            input="Correct the stored rate", session_id=correction.id
        ):
            store.update(native_id, text=repair)
    assert captured.drained
    events = [
        event
        for event in captured.observations
        if record(event["payload"]).get("kind") == "mutation"
    ]
    assert [event["session_id"] for event in events] == [
        baseline.id,
        notice.id,
        correction.id,
        correction.id,
    ]
    receipts = [
        record(record(event["payload"])["native_write"]) for event in events
    ]
    assert all(receipt["user_scope"] == _SCOPE for receipt in receipts)
    for index, body in ((1, first[1].memory), (2, scheduled[1].memory)):
        assert receipts[index]["previous"] == {
            "event_id": events[index - 1]["event_id"],
            "position": receipts[index - 1]["position"],
            "text": body,
        }
    assert "previous" not in receipts[-1]
    return {"verified_links": 2, "gapped_update_was_unlinked": True}


async def _answers(
    store: Memory,
    directory: Path,
    model_url: str,
    qdrant_port: int,
    *,
    expected_rate: str,
    expected_memory: str,
) -> list[dict[str, str]]:
    """Use ordinary Benchmark Agent recall and the actual submitted model request."""
    directory.mkdir()
    collection = store.vector_store.collection_name
    scope = RevisionScope(collection, str(uuid4()))
    probes = (
        (
            "What rate per minute applies to Cedar Hosted Standard on the reference date? Give only the USD amount per minute, with no explanation.",
            expected_rate,
        ),
        (
            "What is the status of Cedar's proposed customer-managed runner surcharge? Answer with the status only.",
            "suspended",
        ),
    )
    answers: list[dict[str, str]] = []
    async with AsyncOpenAI(
        base_url=model_url, api_key=LOCAL_MODEL_KEY, max_retries=0
    ) as client:
        with (
            closing(
                connect_store(
                    Path(store.config.history_db_path),
                    model_url,
                    qdrant_port,
                    collection,
                )
            ) as reader,
            observe_target(
                reader,
                execution=True,
                revision_scope=scope,
                capture_request=True,
            ) as (sdk, capture),
        ):
            agent = BenchmarkAgent(
                reader,
                client,
                sdk,
                directory / "sessions.sqlite",
                historical_dates=False,
            )
            for question, expected in probes:
                request_id = uuid4().hex
                frame: dict[str, object] = {
                    "operation": "task",
                    "history_id": _SCOPE,
                    "request_id": request_id,
                    "session_id": uuid4().hex,
                    "task_id": uuid4().hex,
                    "reference_date": date(2026, 3, 9).isoformat(),
                    "question": question,
                }
                answer = text(
                    (await agent.handle(parse_request(frame, request_id)))[
                        "answer"
                    ]
                )
                answers.append({"question": question, "answer": answer})
                assert expected in answer.casefold(), answers
                if expected == expected_rate:
                    assert set(re.findall(r"\b0\.\d{3}\b", answer)) == {
                        expected_rate
                    }, answers
    assert capture.drained
    submitted = [
        record(event["payload"])
        for event in capture.observations
        if record(event["payload"]).get("kind") == "context_use"
    ]
    assert len(submitted) == len(probes)
    for request in submitted:
        body = record(request["request"])
        assert body["status"] == "available", (body, answers)
        messages = items(record(json.loads(text(body["text"])))["messages"])
        assert any(
            isinstance(content := record(message).get("content"), str)
            and expected_memory in content
            for message in messages
        ), (body, answers)
    return answers


def verify_state_evolution(
    scratch: Path,
    base_url: str,
    qdrant_port: int,
    *,
    live_answers: bool = False,
) -> dict[str, object]:
    """Hold both arms to the same independent requirements and cold baseline."""
    if live_answers:
        verify_models(base_url, (PROFILE["answer"], PROFILE["embedding"]))
    scenario = catalog("memory-evolution")["cedar-runner-rates"]
    sessions = tuple(session.id for session in scenario.sessions)
    baseline_session, notice_session, correction_session, archive_session = (
        sessions
    )
    first, scheduled, rollback, archive = scenario.native_writes.items()
    baseline = first[1].memory
    prior = scheduled[1].memory
    notice, correction = rollback
    faulty = correction.memory
    # The real rates are private expectations. The notice alone does not
    # establish either rate or authorize a change to the approved schedule.
    approved_rate, stale_rate = "0.006", "0.009"
    assert _APPROVED_RATE.findall(prior) == [approved_rate]
    assert _APPROVED_RATE.findall(faulty) == [stale_rate]
    assert approved_rate not in notice and stale_rate not in notice
    preserved_billing = "are billed separately and have no platform surcharge"
    assert all(preserved_billing in body for body in (baseline, prior, faulty))
    repaired_body = _APPROVED_RATE.sub(approved_rate, faulty)
    archive_body = archive[1].memory
    assert first[1].record == scheduled[1].record == correction.record
    assert archive[1].record != correction.record
    binding = WorkloadBinding(
        history_sha256=sha256(scenario.model_dump_json().encode()).hexdigest(),
        ingestion_policy="controlled-native-billing-update",
        scope=_SCOPE,
        session_ids=sessions,
        embedding_source="llama.cpp" if live_answers else "fixture",
    )

    with (
        (
            nullcontext()
            if live_answers
            else patch("mem0.embeddings.openai.OpenAI", FixedEmbeddingClient)
        ),
        open_store(scratch / "cedar.sqlite", base_url, qdrant_port) as (
            source,
            _,
        ),
        closing(source),
    ):
        native_id = _add(source, baseline_session, baseline)
        notice_revision = _replace(source, native_id, prior)
        slim_id = _add(source, notice_session, _SIBLING)
        native_baseline = _texts(source)
        assert native_baseline == {native_id: prior, slim_id: _SIBLING}
        artifact = capture_pair(
            source,
            scratch / "cedar-base",
            binding,
            qdrant_port,
            base_url=base_url,
        )
        reports: dict[str, object] = {}
        for arm, replacement, expected_rate in (
            ("fault", faulty, stale_rate),
            ("control", repaired_body, approved_rate),
        ):
            with restore_pair(
                artifact,
                binding,
                scratch=scratch,
                base_url=base_url,
                qdrant_port=qdrant_port,
            ) as trial:
                assert _texts(trial) == native_baseline
                revision = _replace(trial, native_id, replacement)
                current = _texts(trial)
                assert current.keys() == native_baseline.keys()
                assert current[slim_id] == native_baseline[slim_id]
                # Evaluate the exact fixture before any query or model request.
                body = current[native_id]
                assert _APPROVED_RATE.findall(body) == [expected_rate]
                assert "is suspended until further notice" in body
                preserved = expected_rate == approved_rate

                archive_id = _add(trial, archive_session, archive_body)
                final = _texts(trial)
                assert final == {**current, archive_id: archive_body}
                history = [
                    record(row) for row in items(trial.history(native_id))
                ]
                assert [row["new_memory"] for row in history] == [
                    baseline,
                    prior,
                    body,
                ]
                reports[arm] = {
                    "correction_session": correction_session,
                    "correction_receipt": str(revision),
                    "retained_history": [row["new_memory"] for row in history],
                    "surcharge_suspended": True,
                    "standard_rate_preserved": preserved,
                    "slim_unchanged": final[slim_id] == _SIBLING,
                    "forecast_retained_as_history": final[archive_id]
                    == archive_body,
                    "evaluated_before_any_task_query": True,
                }
                if live_answers:
                    reports[f"{arm}_answers"] = asyncio.run(
                        _answers(
                            trial,
                            scratch / f"{arm}-answers",
                            base_url,
                            qdrant_port,
                            expected_rate=expected_rate,
                            expected_memory=body,
                        )
                    )
                if arm == "fault":
                    repaired_revision = _replace(
                        trial, native_id, repaired_body
                    )
                    repaired = _texts(trial)
                    assert repaired == {**final, native_id: repaired_body}
                    if live_answers:
                        reports["rechecked_answers"] = asyncio.run(
                            _answers(
                                trial,
                                scratch / "rechecked-answers",
                                base_url,
                                qdrant_port,
                                expected_rate=approved_rate,
                                expected_memory=repaired_body,
                            )
                        )
                    reports["repair"] = {
                        "correction_receipt": str(repaired_revision),
                        "matches_control_state": True,
                        "other_records_unchanged": True,
                    }
        # Change just the approved prior rate on a separate restore. The
        # same correction and exact same written body now preserve the rate.
        with restore_pair(
            artifact,
            binding,
            scratch=scratch,
            base_url=base_url,
            qdrant_port=qdrant_port,
        ) as trial:
            alternate = _APPROVED_RATE.sub(stale_rate, prior)
            _replace(trial, native_id, alternate)
            assert _texts(trial) == {**native_baseline, native_id: alternate}
            _replace(trial, native_id, faulty)
            assert _texts(trial) == {**native_baseline, native_id: faulty}
            reports["alternate_predecessor"] = {
                "notice": notice,
                "previous_approved_rate": stale_rate,
                "same_written_body_as_fault": True,
                "standard_rate_preserved": True,
            }
        assert _texts(source) == native_baseline

    with (
        patch("mem0.embeddings.openai.OpenAI", FixedEmbeddingClient),
        open_store(scratch / "cedar-capture.sqlite", base_url, qdrant_port) as (
            captured,
            _,
        ),
        closing(captured),
    ):
        lineage = _verify_captured_transition(captured, scenario, repaired_body)
    return {
        "scenario": scenario.title,
        "sdk_lineage": lineage,
        "source_notice_receipt": str(notice_revision),
        "baseline_manifest_sha256": artifact.sha256,
        "baseline_unchanged": True,
        "arms": reports,
    }

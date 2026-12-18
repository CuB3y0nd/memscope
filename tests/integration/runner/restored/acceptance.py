"""Qualify restored tasks against a real answer provider and scoped Journals."""

import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from benchmark_agent.profile import PROFILE

from runner.gateway import CHAT, EMBED, EmbeddingGrant, answer_gateway
from runner.restored.capture_socket import CAPTURE_ORIGIN, capture_gateway
from runner.restored.launch import (
    RestoredCapabilities,
    RestoredResult,
    run_restored,
)

if TYPE_CHECKING:
    from transport.http import WireObject


@dataclass(frozen=True)
class AttemptJournal:
    """An attempt's disposable Journal and distinct read and ingest grants."""

    origin: str
    read_token: str = field(repr=False)
    capture: WireObject = field(repr=False)

    @property
    def port(self) -> int:
        """Require the disposable test server's exact loopback origin."""
        port = urlsplit(self.origin).port
        if port is None or self.origin != f"http://127.0.0.1:{port}":
            raise ValueError("Expected a disposable loopback Journal")
        return port

    @contextmanager
    def guest_capture(self, scratch: Path) -> Iterator[Path]:
        """Allow only this attempt's SDK bootstrap and ingest operations."""
        from transport.sdk import sdk_environment

        authorized = frozenset(
            f"Bearer {self.capture[role]['ingest_token']}"
            for role in ("backend", "execution")
        )
        with (
            capture_gateway(
                scratch,
                self.port,
                authorized,
                f"Bearer {self.capture['sdk']['token']}",
            ) as capture,
            sdk_environment(CAPTURE_ORIGIN, capture=self.capture),
        ):
            yield capture


@dataclass(frozen=True)
class CapturedRun:
    """Evidence for comparing independently restored attempts.

    Attributes:
        request_id: Request identity assigned by the Worker.
        run_id: Run identity recorded by the Execution Hook.
        producer_ids: Producers that reported this attempt's observations.
        model_request: Captured structured request supplied to the provider.
        capture_completion: Producer claims from the stopped application.
    """

    request_id: str
    run_id: str
    producer_ids: frozenset[str]
    model_request: dict[str, object]
    start_event_id: str
    start_position: str
    result_event_id: str
    answer: str
    capture_completion: dict[str, object]


def comparison_journals() -> tuple[AttemptJournal, AttemptJournal]:
    """Load the two disposable Journals provisioned before the workload."""
    from transport.http import BASE_URL, CAPTURE, READ_TOKEN

    other = json.loads(
        Path("restored-capture.json").read_text(encoding="utf-8")
    )
    first = AttemptJournal(BASE_URL, READ_TOKEN, CAPTURE)
    second = AttemptJournal(
        os.environ["MEMSCOPE_RESTORED_URL"],
        os.environ["MEMSCOPE_RESTORED_READ_TOKEN"],
        other,
    )
    assert first.port != second.port
    sources = {
        grant["id"]
        for journal in (first, second)
        for grant in (journal.capture["backend"], journal.capture["execution"])
    }
    assert len(sources) == 4
    for journal, peer in ((first, second), (second, first)):
        _verify_peer_denials(journal, peer)
    return first, second


def _verify_peer_denials(journal: AttemptJournal, peer: AttemptJournal) -> None:
    """Prove either peer's read and ingest grants are rejected."""
    from transport.http import request

    request("events", 401, origin=journal.origin, token=peer.read_token)
    for role in ("backend", "execution"):
        request(
            "events",
            401,
            origin=journal.origin,
            token=peer.capture[role]["ingest_token"],
            events=[],
        )


def verify_restored_capture(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    native_scope: str,
    question: str,
    expected_recall: tuple[str, str] | None,
    canary: Path,
    model_port: int,
    journal: AttemptJournal,
    *,
    live_embeddings: bool = False,
    expected_records: int | None = None,
    before_tasks: Callable[[bytes], None] | None = None,
    request_ids: tuple[str, ...] = (),
    normal_question: str | None = None,
    retain_usage: Callable[[list[dict[str, object]]], None] | None = None,
    retain_capture_completion: Callable[[dict[str, object]], None]
    | None = None,
) -> tuple[CapturedRun, ...]:
    """Launch the approved workload and verify each actual task in order.

    The disposable test Journal grants writes to two sources scoped to the
    attempt. SDK delivery remains on its background threads. The adapter's
    qualification keeps finite collector claims separate from the actual
    task response and Journal observations.

    Args:
        image: Local immutable Target image ID.
        vector_container: The restored Qdrant container and network namespace.
        history: The restored SQLite state directory.
        collection: The restored Qdrant collection used by the application.
        native_scope: The business history identity within the restored state.
        question: Exact task text sent through the ordinary application entry.
        expected_recall: Optional exact native ID and text read from the approved seed.
        canary: Host-only file whose absence the confined Target checks.
        model_port: Loopback port for the pinned local answer model.
        journal: The attempt's disposable Journal and scoped grants.
        live_embeddings: Use the pinned real embedder for this exact question.
        expected_records: Number of points verified in the restored checkpoint.
        before_tasks: Verify and retain the supervisor readback before actual dispatch.
        request_ids: Owner-reserved identities in exact task dispatch order.
        normal_question: Approved follow-up normal task, if any.
        retain_usage: Record actual provider usage, including failed calls.
        retain_capture_completion: Durable owner-side report sink called before cleanup.

    Returns:
        Correlated request, Run and observed model input for this attempt.
    """
    questions = (
        (question,) if normal_question is None else (question, normal_question)
    )
    answer = PROFILE["answer"]
    embedding = PROFILE["embedding"]
    grant = EmbeddingGrant(embedding, question) if live_embeddings else None
    with TemporaryDirectory(prefix="restored-qualify-") as directory:
        scratch = Path(directory)
        model = None
        try:
            with (
                journal.guest_capture(scratch) as capture,
                answer_gateway(
                    model_port,
                    answer,
                    embedding=grant,
                    questions=questions,
                ) as model,
            ):
                workload = run_restored(
                    image,
                    vector_container,
                    history,
                    collection,
                    native_scope,
                    questions,
                    canary,
                    capabilities=RestoredCapabilities(
                        model,
                        capture,
                        live_embeddings=live_embeddings,
                        expected_records=expected_records,
                        before_tasks=before_tasks,
                        request_ids=request_ids,
                        retain_capture_completion=retain_capture_completion,
                    ),
                )
        finally:
            if model is not None and retain_usage is not None:
                retain_usage([asdict(call) for call in model.usage])
        expected_calls = ([EMBED, CHAT] if live_embeddings else [CHAT]) * len(
            questions
        )
        if [call.operation for call in model.usage] != expected_calls or any(
            not call.completed for call in model.usage
        ):
            raise RuntimeError("The approved model calls were not completed")
        usage = model.usage[-1]
        if (
            usage.provider_status != 200
            or usage.input_tokens is None
            or usage.output_tokens is None
            or model.address.exists()
            or capture.exists()
        ):
            raise RuntimeError(
                "Real answer usage or capability removal was not verified"
            )

    evidence = tuple(
        _verify_evidence(
            journal,
            reply,
            selected,
            expected_recall if index == 0 else None,
            workload.capture_completion,
        )
        for index, (reply, selected) in enumerate(
            zip(workload.results, questions, strict=True)
        )
    )
    print(
        f"Verified {len(evidence)} restored tasks, ordered native recall, "
        "actual model context, terminal output, metered calls, and cleanup."
    )
    return evidence


def _verify_evidence(
    journal: AttemptJournal,
    reply: RestoredResult,
    question: str,
    expected_recall: tuple[str, str] | None,
    capture_completion: dict[str, object],
) -> CapturedRun:
    """Match the exact Worker request to the scoped Journal event chain."""
    from transport.http import request

    execution_source = journal.capture["execution"]["id"]
    backend_source = journal.capture["backend"]["id"]

    page = request(
        "events?include_runs=true",
        origin=journal.origin,
        token=journal.read_token,
    )
    assert page["next_cursor"] is None
    events = page["events"]
    (start,) = [
        row
        for row in events
        if row["observation"]["payload"]["kind"] == "task_started"
        and row["observation"]["payload"]["input"]["status"] == "available"
        and json.loads(row["observation"]["payload"]["input"]["text"])[
            "request_id"
        ]
        == reply.request_id
    ]
    assert start["source_id"] == execution_source
    start_event = start["observation"]
    recorded = json.loads(start_event["payload"]["input"]["text"])
    assert recorded["request_id"] == reply.request_id
    assert recorded["question"] == question
    run_id = start_event["run_id"]
    events = [
        row for row in events if row["observation"].get("run_id") == run_id
    ]
    through = page["through"]
    run = request(
        f"runs/{execution_source}/{run_id}?through={through}",
        origin=journal.origin,
        token=journal.read_token,
    )
    assert run["start"]["event_id"] == start_event["event_id"]
    assert run["result"]["outcome"] == "completed"
    assert run["result"]["output"] == reply.result["answer"]
    (recall,) = run["recalls"]["searches"]
    assert recall["source_id"] == backend_source and recall["query"] == question
    hit = recall["hits"][0]
    expected_memory = hit["text"]
    if expected_recall is not None:
        assert (hit["native_id"], expected_memory) == expected_recall
    (context,) = [
        row
        for row in events
        if row["observation"]["payload"]["kind"] == "context_use"
    ]
    assert context["source_id"] == execution_source
    assert context["observation"]["run_id"] == run_id
    client_request = context["observation"]["payload"]["request"]
    assert client_request["status"] == "available"
    model_request = json.loads(client_request["text"])
    assert model_request["model"] == PROFILE["answer"]["name"]
    assert model_request["messages"][-1] == {
        "role": "user",
        "content": question,
    }
    (fragment,) = context["observation"]["payload"]["memories"]
    assert fragment["injected"] == {
        "status": "available",
        "text": expected_memory,
    }
    assert fragment["sources"] == [
        {
            "source_id": backend_source,
            "event_id": recall["event_id"],
            "position": 0,
            "native_id": hit["native_id"],
        }
    ]
    (submitted,) = run["contexts"]
    assert submitted["event_id"] == context["observation"]["event_id"]
    (resolved,) = submitted["memories"]
    assert resolved["injected"] == fragment["injected"]
    assert resolved["sources"] == [
        {
            "source_id": backend_source,
            "event_id": recall["event_id"],
            "position": 0,
            "version_id": hit["version_id"],
        }
    ]
    report = run["coverage"]
    assert report["through"] == through
    assert tuple(source["source_id"] for source in report["sources"]) == (
        backend_source,
        execution_source,
    )
    statuses = tuple(str(source["status"]) for source in report["sources"])
    assert statuses == ("unknown", "unknown")
    return CapturedRun(
        reply.request_id,
        run_id,
        frozenset(row["observation"]["producer_id"] for row in events),
        model_request,
        start_event["event_id"],
        start["position"],
        run["result"]["event_id"],
        run["result"]["output"],
        capture_completion,
    )

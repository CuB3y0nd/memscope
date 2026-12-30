"""Qualify restored tasks against a real answer provider and scoped Journals."""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark_agent.memory.context import pack
from benchmark_agent.profile import PROFILE
from benchmark_agent.protocol import TaskRequest, parse_request, read_request_id

from benchmarks.runner.gateway import (
    CHAT,
    EMBED,
    EmbeddingGrant,
    answer_gateway,
)
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.restored.launch import (
    RestoredCapabilities,
    RestoredResult,
    run_restored,
)


class IncompleteCapture(ValueError):
    """The execution returned without uniquely qualified observations."""


@dataclass(frozen=True)
class CapturedRun:
    """Evidence for comparing independently restored attempts.

    Attributes:
        request_id: Request identity assigned by the Worker.
        run_id: Run identity recorded by the Execution Hook.
        producer_ids: Producers that reported this attempt's observations.
        model_request: Captured structured request supplied to the provider.
        task_date: Calendar day verified on the captured task, when supplied.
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
    task_date: str | None
    capture_completion: dict[str, object]


def verify_restored_capture(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    native_scope: str,
    frames: tuple[dict[str, object], ...],
    expected_recall: tuple[str, str] | None,
    canary: Path,
    model_port: int,
    journal: AttemptJournal,
    *,
    live_embeddings: bool = False,
    expected_records: int | None = None,
    before_tasks: Callable[[bytes], None] | None = None,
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
        frames: Full approved application inputs in exact dispatch order.
        expected_recall: Optional exact native ID and text read from the approved seed.
        canary: Host-only file whose absence the confined Target checks.
        model_port: Loopback port for the pinned local answer model.
        journal: The attempt's disposable Journal and scoped grants.
        live_embeddings: Use the pinned real embedder for this exact question.
        expected_records: Number of points verified in the restored checkpoint.
        before_tasks: Verify and retain the supervisor readback before actual dispatch.
        retain_usage: Record actual provider usage, including failed calls.
        retain_capture_completion: Durable owner-side report sink called before cleanup.

    Returns:
        Correlated request, Run and observed model input for this attempt.
    """
    tasks = tuple(map(qualified_task, frames))
    if (
        len(tasks) not in (1, 2)
        or any(task.history_id != native_scope for task in tasks)
        or len({task.session_id for task in tasks}) != len(tasks)
    ):
        raise ValueError(
            "The approved tasks do not match this isolated workload"
        )
    answer = PROFILE["answer"]
    embedding = PROFILE["embedding"]
    questions = tuple(task.question for task in tasks)
    grant = EmbeddingGrant(embedding, questions[0]) if live_embeddings else None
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
                    model_questions=tuple(
                        task.model_question for task in tasks
                    ),
                ) as model,
            ):
                workload = run_restored(
                    image,
                    vector_container,
                    history,
                    collection,
                    native_scope,
                    frames,
                    canary,
                    capabilities=RestoredCapabilities(
                        model,
                        capture,
                        live_embeddings=live_embeddings,
                        expected_records=expected_records,
                        before_tasks=before_tasks,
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
            zip(workload.results, tasks, strict=True)
        )
    )
    print(
        f"Verified {len(evidence)} restored tasks, ordered native recall, "
        "actual model context, terminal output, metered calls, and cleanup."
    )
    return evidence


def qualified_task(frame: dict[str, object]) -> TaskRequest:
    """Admit only an ordinary read-only Benchmark Agent task the Runner supports."""
    task = parse_request(frame, read_request_id(frame))
    if not isinstance(task, TaskRequest) or task.remember_input:
        raise ValueError(
            "A restored task must be a read-only application request"
        )
    return task


def _verify_evidence(
    journal: AttemptJournal,
    reply: RestoredResult,
    task: TaskRequest,
    expected_recall: tuple[str, str] | None,
    capture_completion: dict[str, object],
) -> CapturedRun:
    """Match the exact Worker request to the scoped Journal event chain."""
    request = journal.reader()

    execution_source = journal.capture["execution"]["id"]
    backend_source = journal.capture["backend"]["id"]

    # The bounded replay can contain several independent rounds. Request
    # the largest allowed single page and reject any truncated inventory.
    page = request("events?include_runs=true&limit=100")
    if page["next_cursor"] is not None:
        raise IncompleteCapture(
            "The isolated attempt exceeds a single evidence page"
        )
    starts = [
        row
        for row in page["events"]
        if row["source_id"] == execution_source
        and row["observation"]["payload"]["kind"] == "task_started"
        and row["observation"]["payload"]["input"]["status"] == "available"
        and json.loads(row["observation"]["payload"]["input"]["text"])[
            "request_id"
        ]
        == reply.request_id
    ]
    if len(starts) != 1:
        raise IncompleteCapture("Expected one complete task entry")
    start = starts[0]
    start_event = start["observation"]
    recorded = json.loads(start_event["payload"]["input"]["text"])
    if recorded != task.frame or start_event["session_id"] != task.session_id:
        raise ValueError(
            "The submitted task differs from its complete approved input"
        )
    run_id = start_event["run_id"]
    events = [
        row
        for row in page["events"]
        if row["observation"].get("run_id") == run_id
    ]
    through = page["through"]
    run = request(f"runs/{execution_source}/{run_id}?through={through}")
    business_date = (
        task.reference_date.isoformat()
        if task.reference_date is not None
        else None
    )
    if (
        run["start"]["event_id"] != start_event["event_id"]
        or (run["start"].get("business_time") or {}).get("date")
        != business_date
        or run["result"]["outcome"] != "completed"
        or run["result"]["output"] != reply.result["answer"]
    ):
        raise ValueError(
            "The terminal observation does not match the restored task"
        )

    searches = run["recalls"]["searches"]
    if len(searches) != 1:
        raise IncompleteCapture("Expected one captured native search")
    recall = searches[0]
    if (
        recall["source_id"] != backend_source
        or recall["query"] != task.question
        or not recall["hits"]
    ):
        raise ValueError(
            "Expected one scoped recall with an observed first hit"
        )
    hit = recall["hits"][0]
    if (
        expected_recall is not None
        and (hit["native_id"], hit["text"]) != expected_recall
    ):
        raise ValueError(
            "The restored search returned a different native record"
        )

    contexts = [
        row
        for row in events
        if row["observation"]["payload"]["kind"] == "context_use"
    ]
    if len(contexts) != 1:
        raise IncompleteCapture("Expected one captured model request")
    context = contexts[0]
    client_request = context["observation"]["payload"]["request"]
    if (
        context["source_id"] != execution_source
        or client_request["status"] != "available"
    ):
        raise IncompleteCapture("The actual application request is unavailable")
    model_request = json.loads(client_request["text"])
    if model_request["model"] != PROFILE["answer"]["name"] or model_request[
        "messages"
    ][-1] != {"role": "user", "content": task.model_question}:
        raise ValueError(
            "An unexpected model or final message reached the provider"
        )

    # Verify every admitted occurrence against the exact ordered search.
    # Equal text does not identify a slot or justify dropping duplicates.
    inserted, placements = pack(
        {
            "results": [
                {"id": row["native_id"], "memory": row["text"]}
                for row in recall["hits"]
            ]
        },
        task.recall,
    )
    fragments = context["observation"]["payload"]["memories"]
    (submitted,) = run["contexts"]
    if (
        not placements
        or submitted["event_id"] != context["observation"]["event_id"]
        or model_request["messages"][1:-1]
        != [{"role": "user", "content": inserted}]
    ):
        raise ValueError(
            "The model did not receive the complete ranked memory input"
        )
    for placed, fragment, resolved in zip(
        placements, fragments, submitted["memories"], strict=True
    ):
        origin = {
            "source_id": backend_source,
            "event_id": recall["event_id"],
            "position": placed.position,
        }
        hit = recall["hits"][placed.position]
        if (
            fragment["injected"] != {"status": "available", "text": placed.text}
            or fragment["sources"] != [{**origin, "native_id": placed.identity}]
            or resolved["injected"] != fragment["injected"]
            or resolved["sources"]
            != [{**origin, "version_id": hit["version_id"]}]
        ):
            raise ValueError(
                "Submitted memory does not match its original recall position"
            )

    # An open-ended producer has no completeness guarantee. Core separately
    # reconciles both finite producer reports before accepting the arm.
    report = run["coverage"]
    coverage = [(r["source_id"], r["status"]) for r in report["sources"]]
    if report["through"] != through or coverage != [
        (backend_source, "unknown"),
        (execution_source, "unknown"),
    ]:
        raise IncompleteCapture(
            "Unexpected source coverage or a reported capture gap"
        )
    return CapturedRun(
        reply.request_id,
        run_id,
        frozenset(row["observation"]["producer_id"] for row in events),
        model_request,
        start_event["event_id"],
        start["position"],
        run["result"]["event_id"],
        run["result"]["output"],
        business_date,
        capture_completion,
    )

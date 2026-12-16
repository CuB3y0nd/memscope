"""Time the ordinary Benchmark Agent independently of source screening.

Only this disposable development launcher knows a task schedule. A separate
reader follows committed Journal events. Neither the Target nor the scheduler
receives screening results, model receipts or instructions to delay a task.
"""

import argparse
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, monotonic_ns, sleep
from urllib.parse import quote, urlsplit
from uuid import uuid4

from agents import set_tracing_disabled
from benchmark_agent.application import BenchmarkAgent
from benchmark_agent.memory.store import open_store
from benchmark_agent.model.client import answer_client
from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import model_url
from benchmark_agent.protocol import parse_request
from journal_evidence import ReadResource, journal_reader, save_journal

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.inputs.prepared import read_prepared
from runner.discovery.clock import schedule
from runner.probes.history import recording, seal
from runner.probes.plan import digest, read

_DELIVERY_SECONDS = 10
_NS = 1_000_000_000


def _snapshot(
    get: ReadResource, root: Path, number: int, start: int, count: int, end: int
) -> None:
    """Collect one ordered add on the reader thread without blocking the app.

    Each add in this profile produces one extraction followed by the actual
    number of returned writes. Never send a task, a future add or a partial
    group to screening. A failed assumption leaves the batch unqualified.
    """
    from transport.http import EXECUTION_SOURCE, SOURCE_ID

    until = monotonic() + _DELIVERY_SECONDS
    while True:
        with TemporaryDirectory(dir=root) as scratch:
            path = Path(scratch) / "cut.json"
            save_journal(get, SOURCE_ID, EXECUTION_SOURCE, None, path)
            snapshot = read(path)
        events = [
            event
            for event in map(record, items(snapshot["events"]))
            if event["source_id"] == SOURCE_ID
            and record(record(event["observation"])["payload"])["kind"]
            in ("operation", "mutation")
        ]
        if len(events) >= start + count:
            break
        if monotonic() >= until:
            raise ValueError("Expected native writes did not reach the Journal")
        sleep(0.15)
    ordered = sorted(events, key=lambda event: int(text(event["position"])))
    save_private(
        root / f"batch-{number}.json",
        {
            "events": ordered[start : start + count],
            "through": snapshot["through"],
            "add_finished_ns": end,
            "snapshot_ns": monotonic_ns(),
        },
    )


async def _task(
    target: BenchmarkAgent, history: str, question: str
) -> dict[str, object]:
    """Use the ordinary entry in a fresh session, retaining actual dispatch time."""
    key = str(uuid4())
    request = parse_request(
        {
            "request_id": key,
            "operation": "task",
            "history_id": history,
            "session_id": str(uuid4()),
            "task_id": str(uuid4()),
            "question": question,
        },
        key,
    )
    started = monotonic_ns()
    result = await target.handle(request)
    if target.trace is None:
        raise ValueError("Missing task observation")
    return {
        "started_ns": started,
        "question": question,
        "answer": result["answer"],
        "run_id": target.trace["run_id"],
    }


async def replay(workload: Path, tasks: Path, root: Path) -> None:
    """Run scheduled questions using separate sessions and one native history."""
    from transport.http import BASE_URL, EXECUTION_SOURCE, READ_TOKEN

    history, task = read_prepared(workload)
    set_tracing_disabled(True)
    plan = read(tasks)
    if task or plan["history_sha256"] != digest(workload):
        raise ValueError("Expected the frozen ingestion-only prefix")
    deadlines = schedule(plan["tasks"])
    port = urlsplit(BASE_URL).port
    if not port:
        raise ValueError("Missing disposable Journal")
    get = journal_reader(port, READ_TOKEN)
    root.mkdir(mode=0o700)
    endpoint = model_url()
    profile = verify_models(endpoint)
    answers = []
    with (
        TemporaryDirectory() as scratch,
        ThreadPoolExecutor(max_workers=1) as reader,
        open_store(
            Path(scratch) / "source.sqlite",
            endpoint,
            int(os.environ["QDRANT_PORT"]),
        ) as (store, _),
        recording(root) as sdk,
    ):
        async with answer_client(endpoint) as client:
            target = BenchmarkAgent(
                store,
                client,
                sdk,
                Path(scratch) / "sessions.sqlite",
                historical_dates=True,
            )
            pending = []
            start = 0
            for i, frame in enumerate(ingestion_requests(history)):
                outcome = await target.handle(
                    parse_request(frame, text(frame["request_id"]))
                )
                end = monotonic_ns()
                count = 1 + integer(outcome["added"])
                pending.append(
                    reader.submit(_snapshot, get, root, i, start, count, end)
                )
                start += count
            if not pending:
                raise ValueError("No source inputs")
            # Owner-side cold capture is inside the timing window. Never
            # move a scheduled deadline to accommodate a slower checkpoint.
            seal(store, workload, history, root, profile)
            print(
                f"Native checkpoint {(monotonic_ns() - end) / _NS:.3f} s",
                flush=True,
            )
            for delay, question in deadlines:
                timeout = (end + delay * _NS - monotonic_ns()) / _NS
                if timeout > 0:
                    await asyncio.sleep(timeout)
                answers.append(
                    await _task(target, history.history_id, question)
                )
            for snapshot in pending:
                snapshot.result()
    through = text(read(root / "journal.json")["through"])
    for answer in answers:
        run = quote(text(answer["run_id"]), safe="")
        answer["run"] = get(
            f"runs/{quote(EXECUTION_SOURCE, safe='')}/{run}?through={through}"
        )
    save_private(
        root / "tasks.json",
        {"plan_sha256": digest(tasks), "models": profile, "tasks": answers},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("workload", "plan", "directory"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    asyncio.run(replay(args.workload, args.plan, args.directory))

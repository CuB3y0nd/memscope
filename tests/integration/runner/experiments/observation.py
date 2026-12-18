"""Compare application behavior under four controlled observation profiles.

Each profile starts in a fresh working copy of the same native
Qdrant and SQLite state. Fixed embeddings remove generation variance.
An optional concurrent workload can only mutate another disposable copy.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from functools import wraps
from hashlib import sha256
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch
from uuid import uuid4

from backends.mem0.suite.observations.model import FixedEmbeddingClient
from benchmark_agent.memory.store import Memory
from memscope import MemScope
from memscope_runner.storage import seal_baseline

from benchmarks.evaluators.journal import check
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.qdrant import COPY_BUDGET
from benchmarks.runner.mem0.replacement import points_digest, read_points
from runner.experiments.cold_copy import _SCOPE, _TEXT, _memory, _recall

_REQUESTS = 100
_PERIOD = 0.04


def _state(store: Memory, native_id: str) -> tuple[str, object, object]:
    """Read immutable control facts outside the measured task path."""
    return (
        points_digest(read_points(store, _SCOPE, with_vectors=True)),
        store.history(native_id),
        store.db.get_last_messages(f"user_id={_SCOPE}"),
    )


def _compete(store: Memory, started: Event, stop: Event) -> int:
    """Change an isolated copy and keep replaying while the primary answers."""
    native_id, _ = _recall(store)[0]
    changed = "The office opens at noon."
    store.update(native_id, changed)
    assert _recall(store) == [(native_id, changed)]
    started.set()
    calls = 0
    while not stop.is_set():
        assert _recall(store) == [(native_id, changed)]
        calls += 1
    return calls


def _measure(
    store: Memory, journal: AttemptJournal | None, expected: tuple[str, str]
) -> dict[str, object]:
    """Subtract the time inside Mem0 from each task before taking percentiles.

    The outer measurement includes application bookkeeping and SDK wrappers.
    Internal hooks called by Mem0 remain in the inner measurement, so the total
    task latency is also compared with the uninstrumented baseline.
    """
    native_search = store.search
    native_times: list[int] = []

    @wraps(native_search)
    def measured(*args: object, **kwargs: object) -> object:
        start = perf_counter_ns()
        result = native_search(*args, **kwargs)
        native_times.append(perf_counter_ns() - start)
        return result

    with patch.object(store, "search", new=measured):
        return _tasks(store, journal, expected, native_times)


def _tasks(
    store: Memory,
    journal: AttemptJournal | None,
    expected: tuple[str, str],
    native_times: list[int],
) -> dict[str, object]:
    """Record paced tasks, excluding SDK startup, shutdown and deliberate waits."""
    sdk = None
    if journal:
        sdk = MemScope(
            url=journal.origin, token=journal.capture["sdk"]["token"]
        )
        assert sdk.wait_until_ready(10)
        assert sdk.instrument(store) is store
    native = store.vector_store
    timings = []
    started = monotonic()
    with patch.object(native, "search", wraps=native.search) as trace:
        for step in range(_REQUESTS):
            sleep(max(0, started + step * _PERIOD - monotonic()))
            before = perf_counter_ns()
            with (
                sdk.task(input="office hours", session_id=_SCOPE)
                if sdk
                else nullcontext() as task
            ):
                hits = _recall(store)
                if task is not None:
                    task.record_result(hits[0][1])
            timings.append(perf_counter_ns() - before)
            assert hits == [expected]
        elapsed = monotonic() - started
        assert trace.call_count == _REQUESTS
        profile = sha256(repr(trace.call_args_list).encode()).hexdigest()
    if sdk:
        reports = sdk.finish()
        assert len(reports) == 2, (sdk.issues, len(reports))
        for report in reports.values():
            assert report and report.delivery == "drained", report
            assert (
                report.known_lost == report.unconfirmed == report.unsettled == 0
            ), report
    assert len(native_times) == _REQUESTS
    outer_times = [
        total - inner
        for total, inner in zip(timings, native_times, strict=True)
    ]

    def percentile(times: list[int], q: int) -> float:
        return round(sorted(times)[ceil(q * _REQUESTS / 100) - 1] / 1e6, 3)

    return {
        "native_calls": trace.call_count,
        "argument_digest": profile,
        "rate": round(_REQUESTS / elapsed, 2),
        "outside_search_p95_ms": percentile(outer_times, 95),
        "search_p95_ms": percentile(native_times, 95),
        **{f"p{q}_ms": percentile(timings, q) for q in (50, 95, 99)},
    }


def main() -> None:
    """Repeat the same timed workload with progressively more competing work."""
    journal = AttemptJournal.from_environment()
    root = Path(os.environ["MEMSCOPE_CHECK_TARGET_DIR"])
    with (
        TemporaryDirectory(dir=root) as tmp,
        patch("mem0.embeddings.openai.OpenAI", FixedEmbeddingClient),
    ):
        scratch = Path(tmp)
        source = scratch / "source"
        source.mkdir()
        with _memory(source) as store:
            store.add(
                _TEXT,
                user_id=_SCOPE,
                metadata={"history_id": _SCOPE},
                infer=False,
            )
            (expected,) = _recall(store)
            original = _state(store, expected[0])
        baseline = seal_baseline(
            source, scratch / "baseline", byte_limit=COPY_BUDGET
        )
        profiles = ("ordinary", "capture", "checks", "competing")
        results = {}
        baseline_p95 = 0.0
        for profile in profiles:
            if profile == "checks":
                check(
                    Path(os.environ["MEMSCOPE_CLI"]),
                    "approve",
                    "-",
                    data={
                        "request_id": str(uuid4()),
                        "name": "Completed",
                        "source_id": journal.capture["execution"]["id"],
                        "preset": "task_completion",
                        "mode": "continuous",
                        "question": {"kind": "preset"},
                        "private": False,
                        "attestation_allowed": False,
                        "empty_reference_allowed": False,
                        "fact_supply_verified": False,
                        "investigation": {
                            "trigger": "manual",
                            "initial_evidence": [],
                        },
                    },
                )
            with (
                baseline.clone(scratch, byte_limit=COPY_BUDGET) as attempt,
                _memory(attempt.directory) as store,
            ):
                assert _state(store, expected[0]) == original
                if profile == "competing":
                    with (
                        baseline.clone(
                            scratch, byte_limit=COPY_BUDGET
                        ) as sibling,
                        _memory(sibling.directory) as copy,
                        ThreadPoolExecutor(max_workers=1) as pool,
                    ):
                        started, stop = Event(), Event()
                        replay = pool.submit(_compete, copy, started, stop)
                        try:
                            if not started.wait(15):
                                stop.set()
                                replay.result()
                                raise TimeoutError(
                                    "No overlapping comparison workload"
                                )
                            summary = _measure(store, journal, expected)
                        finally:
                            stop.set()
                        summary["competing_searches"] = replay.result()
                else:
                    summary = _measure(
                        store,
                        None if profile == "ordinary" else journal,
                        expected,
                    )
                assert _state(store, expected[0]) == original
                p95 = summary["p95_ms"]
                assert isinstance(p95, float)
                if profile == "ordinary":
                    baseline_p95 = p95
                else:
                    # Screen end-to-end latency separately from capture correctness.
                    # These changes can include contention inside the native search.
                    threshold = max(5.0, baseline_p95 * 0.05)
                    change = round(p95 - baseline_p95, 3)
                    summary.update(
                        added_p95_ms=change,
                        allowance_ms=threshold,
                        within_allowance=change <= threshold,
                    )
                results[profile] = summary
                print(profile, json.dumps(summary), flush=True)
        assert len({r["argument_digest"] for r in results.values()}) == 1
        baseline.verify(byte_limit=COPY_BUDGET)


if __name__ == "__main__":
    main()

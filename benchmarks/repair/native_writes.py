"""Apply controlled scenario writes through the observed, isolated native client."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from benchmark_agent.memory.store import Memory
from memscope import MemScope, TaskAuthentication
from memscope_runner.fields import items, record, text

from benchmarks.runner.journal import AttemptJournal
from benchmarks.scenarios import NativeWriteControl


@contextmanager
def replay_writes(
    store: Memory,
    journal: AttemptJournal,
    changes: dict[str, NativeWriteControl],
) -> Iterator[Callable[[dict[str, object]], None]]:
    """Run trusted administrative operations outside the assistant's input path."""
    config = record(journal.capture["execution_authentication"])
    principal = TaskAuthentication(
        text(config["issuer"]),
        text(config["trusted_change_subject"]),
        text(config["method"]),
    )
    sdk = MemScope(
        url=journal.origin, token=text(journal.capture["sdk"]["token"])
    )
    records: dict[str, str] = {}

    def apply(frame: dict[str, object]) -> None:
        notice = text(frame["question"])
        change = changes.get(notice)
        if change is None:
            return
        session = text(frame["session_id"])
        history = text(frame["history_id"])
        day = frame.get("reference_date")
        # The simulated administrative entry uses the same authored business
        # day as the conversation. Its captured input freezes that day with
        # the notice instead of asking the reviewer to infer it from receipt time.
        submitted = (
            notice
            if day is None
            else f"Business reference date: {text(day)}\n{notice}"
        )
        with sdk.task(
            input=submitted, session_id=session, principal=principal
        ) as task:
            if change.record in records:
                store.update(records[change.record], text=change.memory)
            else:
                (created,) = items(
                    store.add(
                        change.memory,
                        user_id=history,
                        run_id=session,
                        metadata={"history_id": history},
                        infer=False,
                    )["results"]
                )
                records[change.record] = text(record(created)["id"])
            task.record_result({"updated_record": records[change.record]})

    try:
        sdk.instrument(store)
        if not sdk.wait_until_ready(8):
            raise RuntimeError("The trusted change writer could not connect")
        yield apply
    finally:
        completion = sdk.finish()
        if any(
            item is None or item.delivery != "drained"
            for item in completion.values()
        ):
            raise RuntimeError(
                "The trusted change writer did not drain its evidence"
            )

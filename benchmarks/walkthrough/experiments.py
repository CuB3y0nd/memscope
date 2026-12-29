"""Register and advance user-approved isolated context experiments."""

import logging
from typing import Mapping, Protocol

from memscope_runner.fields import items, record, text
from memscope_runner.worker import WORKER, dispatch, read
from memscope_runner.workflow import Owner

from benchmarks.walkthrough.retry import RecallRetry


def register_usage_experiments(
    owner: Owner, retries: Mapping[str, RecallRetry]
) -> dict[str, str]:
    """Persist each proposed recall patch without granting execution."""
    experiments = {}
    for request, retry in retries.items():
        original = read(retry.original_task)
        frame = record(original["frame"])
        recall = record(frame["recall"])
        experiment = dispatch(
            WORKER,
            "context_repair",
            {
                "method": "register",
                "params": {
                    "finding": retry.finding,
                    "request_id": request,
                    "question": text(frame["question"]),
                    "original_answer": text(original["answer"]),
                    "original_recall": {
                        "top_k": recall["top_k"],
                        "limit": recall["limit"],
                    },
                    "repair_recall": {
                        "top_k": retry.top_k,
                        "limit": retry.limit,
                    },
                },
            },
            database=owner.database,
        )
        experiments[request] = text(experiment["experiment_id"])
    return experiments


def advance_usage_experiments(
    owner: Owner,
    desk: "Desk",
    retries: Mapping[str, RecallRetry],
    experiments: Mapping[str, str],
) -> None:
    """Claim approved experiments and queue each isolated retry exactly once."""
    for request, experiment_id in experiments.items():
        retry = retries[request]
        finding = retry.finding
        path = f"findings/{finding['id']}/{finding['revision']}/context-repairs"
        try:
            matches = [
                row
                for row in map(record, items(owner.api(path)["experiments"]))
                if row["experiment_id"] == experiment_id
            ]
            if len(matches) != 1 or matches[0]["state"] != "approved":
                continue
            dispatch(
                WORKER,
                "context_repair",
                {"method": "begin", "params": {"experiment_id": experiment_id}},
                database=owner.database,
            )
            if not desk.approve_retry(request) or not desk.request_retry(request):
                complete_usage_experiment(
                    owner,
                    experiment_id,
                    False,
                    "The isolated retry could not be queued.",
                )
        except Exception:
            logging.exception("Could not advance context repair %s", experiment_id)


def complete_usage_experiment(
    owner: Owner,
    experiment_id: str,
    success: bool,
    answer_or_detail: str,
) -> None:
    """Record the actual isolated answer or a terminal execution failure."""
    dispatch(
        WORKER,
        "context_repair",
        {
            "method": "complete",
            "params": {
                "experiment_id": experiment_id,
                "success": success,
                "answer": answer_or_detail if success else None,
                "detail": None if success else answer_or_detail,
            },
        },
        database=owner.database,
    )


class Desk(Protocol):
    """Type-only protocol for the replay queue used by the walkthrough."""

    def approve_retry(self, request: str) -> bool:
        """Mark one Core-approved experiment as ready to queue."""
        ...

    def request_retry(self, request: str) -> bool:
        """Queue one accepted retry."""
        ...

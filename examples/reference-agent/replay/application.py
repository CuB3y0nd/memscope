"""Run the reference application's native memory and real answer boundaries."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from importlib.metadata import version
from typing import TYPE_CHECKING

from memscope import BusinessTime, MemScope, Origin

from replay.ingestion import ingest
from replay.memory.qualification import qualify_backend, reference_profile
from replay.memory.store import EMBEDDING_MODEL, EXTRACTION_MODEL, Memory
from replay.model.answer import ToolStatus, answer_question
from replay.model.bash import Bash
from replay.model.context import RequestContext
from replay.profile import PROFILE
from replay.protocol import IngestRequest, Request, TaskRequest

if TYPE_CHECKING:
    from ollama import Client


class ReferenceTarget:
    """A minimal Target retaining one native store throughout its attempt."""

    def __init__(
        self,
        store: Memory,
        model: Client,
        sdk: MemScope,
        *,
        historical_dates: bool,
        bash: Bash | None = None,
    ) -> None:
        """Bind existing clients once before handling any actual request."""
        self.store, self.model = sdk.instrument(store, model)
        self.sdk = sdk
        self.bash = bash
        self.historical_dates = historical_dates
        self.trace: dict[str, object] | None = None
        self.backend_source = sdk.source_of(self.store)
        self.profile = (
            qualify_backend(self.store, reference_profile())
            if self.backend_source is not None
            else None
        )

    def handle(self, request: Request) -> dict[str, object]:
        """Run one permitted business operation through the same application."""
        if isinstance(request, IngestRequest):
            return {
                "added": ingest(
                    self.store, request, historical_dates=self.historical_dates
                )
            }
        return {"answer": self._answer(request)}

    def _answer(self, request: TaskRequest) -> str:
        """Return the observed business answer before transport framing."""
        business_time = (
            BusinessTime.from_task_input(date="/reference_date")
            if request.reference_date is not None
            else None
        )
        with self.sdk.task(
            input=request.frame,
            session_id=request.session_id,
            business_time=business_time,
        ) as scope:
            runtime = self._runtime()
            trace: dict[str, object] = {
                "request_id": request.request_id,
                "task_id": request.task_id,
                "history_id": request.history_id,
                "session_id": request.session_id,
                "run_id": scope.run_id,
                "backend_source_id": self.backend_source,
                "execution_source_id": self.sdk.execution_source,
                "backend_profile": asdict(self.profile)
                if self.profile
                else None,
                "question_date": request.reference_date.isoformat()
                if request.reference_date is not None
                else None,
                "runtime": runtime,
            }
            self.trace = trace
            hits = self.store.search(
                request.question,
                filters={
                    "user_id": request.history_id,
                    "history_id": request.history_id,
                },
                top_k=3,
            )
            recall_event = scope.recall_event(hits)
            trace["retrieval_event_id"] = recall_event
            native_id, memory = _first_hit(hits)
            context_events: list[str | None] = []

            @contextmanager
            def observe_context(context: RequestContext) -> Iterator[None]:
                origins: list[Origin] = []
                if context.memory_span is not None:
                    index, span = context.memory_span
                    origins.append(
                        {
                            "message_index": index,
                            "span": span,
                            "sources": [(hits, 0)],
                        }
                    )
                previous = len(scope.context_events)
                try:
                    with self.sdk.context(
                        context.messages,
                        origins=origins,
                        complete=self.bash is None,
                    ):
                        yield
                finally:
                    events = scope.context_events
                    context_events.append(
                        events[-1] if len(events) == previous + 1 else None
                    )

            def observe_tool(
                name: str,
                arguments: dict[str, object],
                result: str | None,
                status: ToolStatus,
            ) -> None:
                scope.record_tool(
                    name,
                    arguments=arguments,
                    result=result,
                    status=status,
                )

            reply = answer_question(
                self.model,
                request.question,
                memory,
                reference_date=request.reference_date,
                bash=self.bash,
                observe_context=observe_context,
                observe_tool=observe_tool,
            )
            scope.record_result(reply.answer)
            trace["context_use"] = (
                {"text": memory, "recall_position": 0, "native_id": native_id}
                if recall_event is not None
                and memory is not None
                and context_events[0] is not None
                else None
            )
            trace["model_requests"] = [
                {**submitted, "context_event_id": event_id}
                for submitted, event_id in zip(
                    reply.requests, context_events, strict=True
                )
            ]
            trace["output"] = reply.answer
            runtime["answer_model"] = reply.model
            return reply.answer

    def _runtime(self) -> dict[str, object]:
        """Record the actual application profile in the private replay trace."""
        return {
            "mem0ai": version("mem0ai"),
            "qdrant_client": version("qdrant-client"),
            "sqlite": sqlite3.sqlite_version,
            "ollama": version("ollama"),
            "extraction_model": EXTRACTION_MODEL,
            "embedding_model": EMBEDDING_MODEL,
            "answer_model": PROFILE["answer"]["tag"],
            "tools": [self.bash.name] if self.bash is not None else [],
            "observation_date_policy": (
                "supplied_business_date"
                if self.historical_dates
                else "unmodified_native_date"
            ),
            "profile": PROFILE,
        }


def _first_hit(hits: object) -> tuple[str | None, str | None]:
    """Read the first native result without sorting or substituting evidence."""
    if type(hits) is not dict:
        return None, None
    results = hits.get("results")
    if type(results) is not list or not results or type(results[0]) is not dict:
        return None, None
    identity, memory = results[0].get("id"), results[0].get("memory")
    if type(identity) is str and type(memory) is str and memory:
        return identity, memory
    return None, None

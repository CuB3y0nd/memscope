"""Use the native Agents SDK to answer one real task after Mem0 recall."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import date
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from agents import (
    Agent,
    ModelSettings,
    OpenAIChatCompletionsModel,
    RunConfig,
    RunContextWrapper,
    Runner,
    SQLiteSession,
)
from agents.lifecycle import RunHooksBase
from agents.run_config import CallModelData, ModelInputData
from memscope import BusinessTime, MemScope, Origin
from openai import AsyncOpenAI

from benchmark_agent.ingestion import ingest
from benchmark_agent.memory.context import (
    Placement,
    RecordedRecall,
    assemble_reply,
)
from benchmark_agent.memory.qualification import (
    qualify_backend,
    reference_profile,
)
from benchmark_agent.memory.store import Memory
from benchmark_agent.model.bash import Bash
from benchmark_agent.model.prompt import (
    INSTRUCTIONS,
    MEMORY_PREFIX,
    TOOL_INSTRUCTIONS,
)
from benchmark_agent.profile import ANSWER_TIMEOUT_SECONDS, PROFILE
from benchmark_agent.protocol import (
    AnswerLimitExceeded,
    IngestRequest,
    Message,
    Request,
    TaskRequest,
)

if TYPE_CHECKING:
    from agents import TResponseInputItem
    from agents.items import ModelResponse

_MAX_ANSWER_BYTES = 16 * 1024


class AnswerError(RuntimeError):
    """The model did not deliver a usable answer within the approved profile."""


class _Turns(RunHooksBase[None, Agent[None]]):
    """Retain the declared tool input and the actual observed model-turn count."""

    def __init__(self, memory: str | None) -> None:
        """Keep the current recall separate from the stored conversation."""
        self.memory = memory
        self.requests: list[dict[str, object]] = []

    async def on_llm_start(
        self,
        context: RunContextWrapper[None],
        agent: Agent[None],
        system_prompt: str | None,
        input_items: list[TResponseInputItem],
    ) -> None:
        """Record the SDK's input view for the local trace cross-check."""
        results: list[dict[str, object]] = []
        names: dict[str, str] = {}
        for item in input_items:
            match item.get("type"):
                case "function_call":
                    if isinstance(
                        call := item.get("call_id"), str
                    ) and isinstance(name := item.get("name"), str):
                        names[call] = name
                case "function_call_output":
                    output = item.get("output")
                    caller = item.get("call_id")
                    if isinstance(caller, str) and isinstance(output, str):
                        results.append(
                            {"name": names.get(caller), "content": output}
                        )
        self.requests.append(
            {"memory_context": self.memory, "tool_results": results}
        )

    async def on_llm_end(
        self,
        context: RunContextWrapper[None],
        agent: Agent[None],
        response: ModelResponse,
    ) -> None:
        """Fail the task when the actual completion exhausted its allowance."""
        if (
            response.usage.output_tokens
            >= PROFILE["answer"]["options"]["max_tokens"]
        ):
            raise AnswerLimitExceeded(
                "Model exhausted the configured output budget"
            )


class BenchmarkAgent:
    """Retain the attempt's Mem0 and SQLiteSession state across ordered requests."""

    def __init__(
        self,
        memory: Memory,
        client: AsyncOpenAI,
        sdk: MemScope,
        session_db: Path,
        *,
        historical_dates: bool,
        bash: Bash | None = None,
        recorded_native_day: date | None = None,
        recorded_recall: RecordedRecall | None = None,
    ) -> None:
        """Attach existing clients once and bind the attempt-local session file."""
        self.memory, client = sdk.instrument(memory, client)
        self.sdk = sdk
        self.model = OpenAIChatCompletionsModel(
            model=PROFILE["answer"]["name"], openai_client=client
        )
        self.session_db = session_db
        self.bash = bash
        self.historical_dates = historical_dates
        self.recorded_native_day = recorded_native_day
        self.recorded_recall = recorded_recall
        self.trace: dict[str, object] | None = None

    async def handle(self, request: Request) -> dict[str, object]:
        """Dispatch original history to Mem0 or one task to the Agents SDK."""
        if isinstance(request, IngestRequest):
            return {
                "added": ingest(
                    self.memory, request, historical_dates=self.historical_dates
                )
            }
        return {"answer": await self._answer(request)}

    async def _answer(self, request: TaskRequest) -> str:
        """Observe the real task, keeping exact recall and conversation scopes."""
        business_time = (
            BusinessTime.from_task_input(date="/reference_date")
            if request.reference_date is not None
            else None
        )
        question = request.model_question
        with self.sdk.task(
            input=request.frame,
            session_id=request.session_id,
            business_time=business_time,
        ) as task:
            hits = self.memory.search(
                request.question,
                filters={
                    "user_id": request.history_id,
                    "history_id": request.history_id,
                },
                top_k=request.recall.top_k,
            )
            recall = task.recall_event(hits)
            if self.recorded_recall is None:
                inserted, placements = assemble_reply(
                    hits,
                    request.recall,
                    self.sdk.reviewed_slots,
                    requires_recall=request.requires_recall,
                )
            else:
                inserted, placements = self.recorded_recall.assemble(
                    hits,
                    request.recall,
                    requires_recall=request.requires_recall,
                )
            turns = _Turns(inserted.removeprefix(MEMORY_PREFIX) or None)
            bash = self.bash
            instructions = (
                f"{INSTRUCTIONS}\n\n{TOOL_INSTRUCTIONS}"
                if bash is not None
                else INSTRUCTIONS
            )
            agent = Agent[None](
                name="Benchmark Agent",
                instructions=instructions,
                model=self.model,
                tools=[bash.tool(task)] if bash is not None else [],
                model_settings=ModelSettings(
                    temperature=PROFILE["answer"]["options"]["temperature"],
                    max_tokens=PROFILE["answer"]["options"]["max_tokens"],
                    parallel_tool_calls=False,
                    store=False,
                    extra_args={"seed": PROFILE["answer"]["options"]["seed"]},
                ),
            )

            messages: list[dict[str, object]] = [
                {"role": "system", "content": instructions}
            ]
            origins: list[Origin] = []
            if inserted:
                messages.append({"role": "user", "content": inserted})
                origins.extend(
                    {
                        "message_index": 1,
                        "span": entry.span,
                        "sources": [(hits, entry.position)],
                    }
                    for entry in placements
                )
            messages.append({"role": "user", "content": question})

            def model_input(call: CallModelData[None]) -> ModelInputData:
                """Supply current recall without writing it into the session."""
                data = call.model_data
                if inserted:
                    data.input.insert(0, {"role": "user", "content": inserted})
                return data

            # Keep the two identifier values distinct even if either contains a slash.
            session_key = json.dumps((request.history_id, request.session_id))
            with (
                self.sdk.context(
                    messages,
                    origins=origins,
                    complete=bash is None,
                    require_memory=request.requires_recall,
                ),
                closing(SQLiteSession(session_key, self.session_db)) as session,
            ):
                async with asyncio.timeout(ANSWER_TIMEOUT_SECONDS):
                    result = await Runner.run(
                        agent,
                        question,
                        session=session,
                        hooks=turns,
                        max_turns=3 if bash is not None else 1,
                        run_config=RunConfig(
                            tracing_disabled=True,
                            call_model_input_filter=model_input,
                        ),
                    )
            answer = result.final_output
            if (
                type(answer) is not str
                or not answer.strip()
                or len(answer.encode()) > _MAX_ANSWER_BYTES
            ):
                raise AnswerError(
                    "The model did not return a bounded final answer"
                )
            self._remember(request, task.memory_source_name("/question"))
            task.record_result(answer)
            self.trace = self._trace(
                request,
                task.run_id,
                recall,
                placements,
                answer,
                turns.requests,
                task.context_events,
            )
            return answer

    def _remember(self, request: TaskRequest, source_name: str | None) -> None:
        """Save the original user input after a completed answer if requested."""
        if request.remember_input:
            ingest(
                self.memory,
                IngestRequest(
                    request.request_id,
                    request.history_id,
                    request.session_id,
                    request.reference_date,
                    (Message("user", request.question, None, None),),
                ),
                historical_dates=self.historical_dates,
                recorded_native_day=self.recorded_native_day,
                source_name=source_name,
            )

    def _trace(
        self,
        request: TaskRequest,
        run_id: str | None,
        recall: str | None,
        placements: list[Placement],
        answer: str,
        requests: list[dict[str, object]],
        contexts: tuple[str, ...],
    ) -> dict[str, object]:
        """Describe the accepted workload for trusted-side Journal verification."""
        backend = self.sdk.source_of(self.memory)
        profile = (
            qualify_backend(self.memory, reference_profile())
            if backend
            else None
        )
        return {
            "request_id": request.request_id,
            "task_id": request.task_id,
            "history_id": request.history_id,
            "session_id": request.session_id,
            "run_id": run_id,
            "backend_source_id": backend,
            "execution_source_id": self.sdk.execution_source,
            "backend_profile": asdict(profile) if profile else None,
            "question_date": request.reference_date.isoformat()
            if request.reference_date is not None
            else None,
            "retrieval_event_id": recall,
            "recall_policy": asdict(request.recall),
            "context_use": [
                {
                    "text": entry.text,
                    "recall_position": entry.position,
                    "native_id": entry.identity,
                }
                for entry in placements
            ],
            "model_requests": [
                {
                    **entry,
                    "context_event_id": contexts[index]
                    if len(contexts) == len(requests)
                    else None,
                }
                for index, entry in enumerate(requests)
            ],
            "output": answer,
            "runtime": {
                "mem0ai": version("mem0ai"),
                "qdrant_client": version("qdrant-client"),
                "sqlite": sqlite3.sqlite_version,
                "openai": version("openai"),
                "openai_agents": version("openai-agents"),
                "extraction_model": PROFILE["extraction"]["name"],
                "embedding_model": PROFILE["embedding"]["name"],
                "answer_model": PROFILE["answer"]["name"],
                "tools": ["bash"] if self.bash is not None else [],
                "observation_date_policy": (
                    "supplied_business_date"
                    if self.historical_dates
                    else "unmodified_native_date"
                ),
                "profile": PROFILE,
            },
        }

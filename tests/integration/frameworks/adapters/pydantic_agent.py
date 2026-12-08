"""PydanticAI tool dispatch for the shared compatibility cases."""

from application import BODY, NOTE_ID, QUERY, AppContext, save, search
from pydantic_ai import Agent, RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel


def run(context: AppContext, *, read: bool) -> tuple[str, str]:
    """Drive the real PydanticAI loop through the same application boundary."""

    def model(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
        if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            return ModelResponse(
                parts=[TextPart("Done." if read else "Saved.")]
            )
        return ModelResponse(
            parts=[
                ToolCallPart("find_notes", {"query": QUERY}, "call")
                if read
                else ToolCallPart(
                    "save_note", {"note_id": NOTE_ID, "body": BODY}, "call"
                )
            ]
        )

    agent = Agent(FunctionModel(model), deps_type=AppContext)

    @agent.tool
    def save_note(ctx: RunContext[AppContext], note_id: int, body: str) -> str:
        return save(ctx.deps, note_id, body)

    @agent.tool
    def find_notes(ctx: RunContext[AppContext], query: str) -> str:
        return search(ctx.deps, query)

    result = agent.run_sync("Save my preference.", deps=context)
    [reply] = [
        part
        for message in result.all_messages()
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]
    assert reply.tool_call_id == "call"
    assert isinstance(reply.content, str)
    return reply.content, result.output

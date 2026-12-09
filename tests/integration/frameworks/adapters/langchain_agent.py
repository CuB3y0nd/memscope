"""LangChain tool dispatch for the shared compatibility cases."""

from collections.abc import Sequence

from application import BODY, NOTE_ID, QUERY, AppContext, save, search
from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage, ToolCall, ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel


class ToolCallingModel(GenericFakeChatModel):
    """Choose one fixed tool call and answer without invoking a provider."""

    def bind_tools(
        self,
        tools: Sequence[object],
        *,
        tool_choice: str | None = None,
        **kwargs: object,
    ) -> ToolCallingModel:
        """Keep the scripted responses when LangChain configures tools."""
        return self


@tool
def save_note(note_id: int, body: str, runtime: ToolRuntime[AppContext]) -> str:
    """Save a text note."""
    return save(runtime.context, note_id, body)


@tool
def find_notes(query: str, runtime: ToolRuntime[AppContext]) -> str:
    """Find notes that match a query."""
    return search(runtime.context, query)


def run(context: AppContext, *, read: bool) -> tuple[str, str]:
    """Drive the real LangChain loop with a fixed model response."""
    selected = find_notes if read else save_note
    chat = ToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="call",
                            name=selected.name,
                            args={"query": QUERY}
                            if read
                            else {"note_id": NOTE_ID, "body": BODY},
                        )
                    ],
                ),
                AIMessage(content="Done." if read else "Saved."),
            ]
        )
    )
    agent = create_agent(chat, tools=[selected], context_schema=AppContext)
    result = agent.invoke(
        {"messages": [HumanMessage(content="Save my preference.")]},
        context=context,
    )
    [reply] = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]
    assert reply.tool_call_id == "call"
    return reply.text, result["messages"][-1].text

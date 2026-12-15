/** A selectable integration example in the Python SDK guide. */
export type Integration = "memory" | "openai" | "agents" | "hooks";

/** Connect examples to the capabilities their real call boundaries observe. */
export const integrations = [
  { id: "memory", label: "Memory only" },
  { id: "openai", label: "OpenAI Python" },
  { id: "agents", label: "OpenAI Agents SDK" },
  { id: "hooks", label: "Task hooks" },
] as const satisfies readonly { id: Integration; label: string }[];

/** Check a value from an integration tab before using it as a selection. */
export function isIntegration(value: string): value is Integration {
  return integrations.some(({ id }) => id === value);
}

/** Attach an existing supported memory client. */
export const memorySample = `from memscope import MemScope
from myapp import memory

sdk = MemScope()
memory = sdk.instrument(memory)`;

/** Record an approved request at a Chat Completions call. */
export const openAiSample = `from openai import OpenAI

from memscope import MemScope
from myapp import build_messages, memory

sdk = MemScope()
memory = sdk.instrument(memory)
client = OpenAI()


def answer(question: str, model: str, *, user_id: str) -> str | None:
    with sdk.task(input=question) as task:
        hits = memory.search(question, filters={"user_id": user_id})
        messages = build_messages(question, hits)
        request = {"model": model, "messages": messages}
        reply = client.chat.completions.create(
            model=model, messages=messages
        )
        text = reply.choices[0].message.content
        task.record_context(request, model=reply.model, response=text)
        task.record_result(text)
        return text`;

/** Observe the task around an existing Agents SDK run. */
export const agentsSample = `from agents import Runner

from memscope import MemScope
from myapp import build_agent, memory

sdk = MemScope()
memory = sdk.instrument(memory)
agent = build_agent(memory)


@sdk.task(input=lambda question: question)
async def answer(question: str):
    result = await Runner.run(agent, question)
    return result.final_output`;

/** Record a tool's outcome at its native call boundary. */
export const toolSample = `from memscope import MemScope
from myapp import lookup_order

sdk = MemScope()


def lookup(order_id: str, session_id: str):
    arguments = {"order_id": order_id}
    with sdk.task(input=arguments, session_id=session_id) as task:
        try:
            result = lookup_order(**arguments)
        except Exception:
            task.record_tool(
                "lookup_order", arguments=arguments,
                result=None, status="failed",
            )
            raise
        task.record_tool("lookup_order", arguments=arguments, result=result)
        task.record_result(result)
        return result`;

/** Bind task input and its actual reference date. */
export const businessTimeSample = `from memscope import BusinessTime, MemScope
from myapp import handle_request

sdk = MemScope()


def handle(request: dict[str, str], session_id: str):
    with sdk.task(
        input=request,
        session_id=session_id,
        business_time=BusinessTime.from_task_input(date="/reference_date"),
    ) as task:
        result = handle_request(request)
        task.record_result(result)
        return result`;

/** Check startup readiness and finish a finite capture workload. */
export const readinessSample = `from memscope import MemScope

sdk = MemScope()

# At startup if a finite workload needs to wait for capture.
connected = sdk.wait_until_ready(timeout=2)
issues = sdk.issues

# During shutdown, after the application has stopped accepting work.
sdk.finish()`;

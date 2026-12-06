"""Run the support decision and observe the context handed to the model client."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from httpx import Request, RequestNotRead
from pydantic import BaseModel, ConfigDict

MODEL = "gemma4:e4b-it-qat"


class SupportDecision(BaseModel):
    """Structured response from the sample support agent."""

    model_config = ConfigDict(extra="forbid", strict=True)

    eligible: bool
    reason: Literal["included_in_plan", "outside_plan"]


@dataclass(frozen=True)
class DecisionTrace:
    """Model output and the observed subscription fragment, when verifiable."""

    model: str
    decision: SupportDecision
    fragment: str | None


def request_context(request: Request) -> str | None:
    """Read the subscription fragment from an assembled chat request."""
    if request.url.path != "/api/chat":
        return None
    try:
        chat = json.loads(request.content)
        message = chat["messages"][-1]
        if message["role"] != "user":
            return None
        fragment = json.loads(message["content"])["subscription_context"]
    except (IndexError, KeyError, RequestNotRead, TypeError, ValueError):
        return None
    return fragment if isinstance(fragment, str) else None


def decide_support(
    ollama_url: str,
    recalled_text: str,
    *,
    on_context: Callable[[str | None], None] | None = None,
) -> DecisionTrace:
    """Ask the model once and attribute context only if the outgoing request verifies it."""
    # Ollama builds a default client on import. Keep it out of request inspection.
    from ollama import Client

    observed: list[str | None] = []

    def observe_request(request: Request) -> None:
        if request.url.path == "/api/chat":
            submitted = request_context(request)
            fragment = submitted if submitted == recalled_text else None
            observed.append(fragment)
            if on_context is not None:
                on_context(fragment)

    client = Client(
        host=ollama_url,
        trust_env=False,
        follow_redirects=False,
        event_hooks={"request": [observe_request]},
    )
    response = client.chat(
        model=MODEL,
        think=False,
        messages=[
            {
                "role": "system",
                "content": (
                    "You decide support eligibility for a specific account and product. "
                    "Basic and Pro both include standard support. Priority support requires Pro. "
                    "Use the requested account, product, and subscription facts in the request. "
                    "Use reason included_in_plan if eligible, otherwise outside_plan. "
                    "Return only the structured decision."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "account": "Maple",
                        "tenant": "Cedar",
                        "product": "Atlas",
                        "request": "priority",
                        "request_date": "2027-01-20",
                        "subscription_context": recalled_text,
                    }
                ),
            },
        ],
        format=SupportDecision.model_json_schema(),
        options={"temperature": 0, "num_ctx": 2048, "num_predict": 128, "seed": 42},
    )
    decision = SupportDecision.model_validate_json(response.message.content or "")
    fragment = recalled_text if observed == [recalled_text] else None
    return DecisionTrace(response.model or MODEL, decision, fragment)

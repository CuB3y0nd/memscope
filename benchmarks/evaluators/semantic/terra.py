"""Submit one approved semantic predicate through the independent Responses API."""

import http.client
import json
import os
import re
from dataclasses import dataclass, field

from benchmarks.evaluators.semantic.prompt import (
    MAX_RESPONSE_BYTES,
    SCHEMA,
    SYSTEM,
    predicate_text,
)
from benchmarks.inputs.json_fields import integer, items, record, text

MODEL = "gpt-6.1-terra"
REASONING = "low"
MAX_INPUT_TOKENS = 4096
MAX_OUTPUT_TOKENS = 512
REQUEST_TIMEOUT = 30
RESPONSE_MODEL = re.compile(r"gpt-6\.1-terra(?:-\d{4}-\d{2}-\d{2})?")


@dataclass(frozen=True)
class TerraReview:
    """Separate model access for one approved, explicitly dispatched review."""

    _api_key: str = field(repr=False)

    @classmethod
    def approved(cls, allow_egress: bool) -> "TerraReview":
        """Require approval and the evaluator's API key before touching the network."""
        if not allow_egress:
            raise ValueError("External review requires --approve-egress")
        api_key = os.environ.get("OPENAI_API_KEY", "")
        if not api_key.strip():
            raise ValueError("Set OPENAI_API_KEY for the independent evaluator")
        return cls(api_key)

    def decide(
        self, criterion: str, actual: tuple[str, ...], evidence: tuple[str, ...]
    ) -> tuple[object, dict[str, object]]:
        """Request a candidate after token counting and retain its usage and model."""
        request: dict[str, object] = {
            "model": MODEL,
            "instructions": SYSTEM,
            "input": predicate_text(criterion, actual, evidence),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "memspec_satisfaction",
                    "schema": SCHEMA,
                    "strict": True,
                }
            },
            "reasoning": {"effort": REASONING},
        }
        count = self._post("/v1/responses/input_tokens", request)
        if not 0 < integer(count["input_tokens"]) <= MAX_INPUT_TOKENS:
            raise ValueError(
                "The authorized evaluation input exceeds its token limit"
            )
        response = self._post(
            "/v1/responses",
            {
                **request,
                "max_output_tokens": MAX_OUTPUT_TOKENS,
                "service_tier": "default",
                "store": False,
            },
        )
        model = text(response["model"])
        if (
            not RESPONSE_MODEL.fullmatch(model)
            or response["status"] != "completed"
        ):
            raise ValueError(
                "The evaluator did not complete with the selected Terra profile"
            )
        usage = record(response["usage"])
        input_tokens = integer(usage["input_tokens"])
        output_tokens = integer(usage["output_tokens"])
        if not (
            0 < input_tokens <= MAX_INPUT_TOKENS
            and 0 < output_tokens <= MAX_OUTPUT_TOKENS
        ):
            raise ValueError("The evaluator exceeded the admitted token limits")
        return _content(response), {
            "method": "openai_entailment",
            "model": model,
            "reasoning": REASONING,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }

    def _post(self, path: str, body: dict[str, object]) -> dict[str, object]:
        """Send a bounded body over TLS to the fixed host without redirects or retries."""
        connection = http.client.HTTPSConnection(
            "api.openai.com", timeout=REQUEST_TIMEOUT
        )
        try:
            connection.request(
                "POST",
                path,
                body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
            )
            with connection.getresponse() as response:
                if response.status != 200:
                    raise ValueError(
                        f"Terra evaluator returned HTTP {response.status}"
                    )
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError(
                        "Terra evaluator response exceeds its byte limit"
                    )
                return record(json.loads(raw))
        except http.client.HTTPException as error:
            raise ValueError(
                "The Terra evaluator HTTP exchange failed"
            ) from error
        finally:
            connection.close()


def _content(response: dict[str, object]) -> object:
    """Accept one completed assistant answer and ignore reasoning metadata."""
    output = [
        item
        for item in map(record, items(response["output"]))
        if item["type"] != "reasoning"
    ]
    if len(output) != 1 or any(
        output[0].get(key) != value
        for key, value in {
            "type": "message",
            "role": "assistant",
            "status": "completed",
        }.items()
    ):
        raise ValueError("Expected a single completed Terra assistant message")
    content = list(map(record, items(output[0]["content"])))
    if len(content) != 1 or content[0]["type"] != "output_text":
        raise ValueError(
            "The evaluator response did not contain a structured decision"
        )
    return json.loads(text(content[0]["text"]))

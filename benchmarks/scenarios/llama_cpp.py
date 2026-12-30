"""Bounded structured inference through the local llama.cpp router."""

import http.client
import json
import os
from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path
from urllib.parse import urlsplit

from memscope_runner.fields import integer, items, record, text

_MAX_RESPONSE_BYTES = 64 * 1024


class LocalOutputLimit(ValueError):
    """The installed model reached its output budget before completing JSON."""


@dataclass(frozen=True)
class LlamaCppModel:
    """One installed model identity at the configured local endpoint."""

    model: str
    digest: str
    timeout: int = 65

    def _request(
        self, path: str, body: bytes | None = None
    ) -> dict[str, object]:
        """Call the numeric loopback address with no proxy or redirect handling."""
        endpoint = urlsplit(
            os.environ.get("MEMSCOPE_MODEL_URL", "http://127.0.0.1:8080/v1")
        )
        if (
            endpoint.scheme != "http"
            or endpoint.hostname != "127.0.0.1"
            or endpoint.username is not None
            or not endpoint.port
            or endpoint.path.rstrip("/") != "/v1"
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError(
                "The local model requires a numeric loopback OpenAI endpoint"
            )
        connection = http.client.HTTPConnection(
            "127.0.0.1", endpoint.port, timeout=self.timeout
        )
        try:
            connection.request(
                "GET" if body is None else "POST",
                path,
                body=body,
                headers={"Content-Type": "application/json"},
            )
            with connection.getresponse() as response:
                if response.status != 200:
                    raise ValueError(
                        f"Local model returned HTTP {response.status}"
                    )
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                if len(raw) > _MAX_RESPONSE_BYTES:
                    raise ValueError(
                        "Local model response exceeds its byte limit"
                    )
                return record(json.loads(raw))
        finally:
            connection.close()

    def verify_model(self) -> None:
        """Verify the installed digest without pulling or selecting a fallback."""
        matches = [
            model
            for model in map(record, items(self._request("/v1/models")["data"]))
            if model.get("id") == self.model
            and model.get("owned_by") == "llamacpp"
        ]
        if len(matches) != 1:
            raise ValueError(
                "The local model requires a unique llama.cpp preset"
            )
        settings = items(record(matches[0]["status"])["args"])
        if settings.count("--model") != 1 or settings[-1] == "--model":
            raise ValueError("The llama.cpp preset does not report an artifact")
        artifact = Path(text(settings[settings.index("--model") + 1]))
        with artifact.open("rb") as model:
            if file_digest(model, "sha256").hexdigest() != self.digest:
                raise ValueError("The installed model digest does not match")

    def complete_json(
        self,
        instructions: str,
        prompt: str,
        schema: object,
        *,
        max_tokens: int,
        max_prompt_tokens: int,
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Request one structured answer with a bounded generation budget."""
        request = {
            "model": self.model,
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "answer",
                    "strict": True,
                    "schema": schema,
                },
            },
            "temperature": 0,
            "max_tokens": max_tokens,
            "store": False,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": prompt},
            ],
        }
        body = json.dumps(request, ensure_ascii=False).encode("utf-8")
        response = self._request("/v1/chat/completions", body)
        choices = items(response["choices"])
        if len(choices) != 1 or response.get("model") != self.model:
            raise ValueError(
                "The local endpoint returned a different model or multiple choices"
            )
        choice = record(choices[0])
        if choice.get("finish_reason") == "length":
            raise LocalOutputLimit(
                "The local model did not finish within its output budget"
            )
        if choice.get("finish_reason") != "stop":
            raise ValueError(
                "The local model stopped without a complete answer"
            )
        usage = record(response["usage"])
        input_tokens = integer(usage["prompt_tokens"])
        output_tokens = integer(usage["completion_tokens"])
        if not (
            0 < input_tokens <= max_prompt_tokens
            and 0 < output_tokens <= max_tokens
        ):
            raise ValueError("The local response exceeds its token limits")
        answer = record(json.loads(text(record(choice["message"])["content"])))
        return answer, {
            "method": "llama_cpp",
            "model": self.model,
            "model_digest": self.digest,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }

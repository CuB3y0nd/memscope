"""Local-only bounded provider for independent entailment candidates."""

import http.client
import json
import os
from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path
from urllib.parse import urlsplit

from benchmarks.evaluators.semantic.prompt import (
    MAX_RESPONSE_BYTES,
    SCHEMA,
    SYSTEM,
    predicate_text,
)
from benchmarks.inputs.json_fields import integer, items, record, text


@dataclass(frozen=True)
class LlamaCppReview:
    """A fixed, installed local model and read deadline for one review run."""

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
                "The local evaluator requires a numeric loopback OpenAI endpoint"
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
                        f"Local evaluator returned HTTP {response.status}"
                    )
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError(
                        "Local evaluator response exceeds its byte limit"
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
                "The local evaluator requires a unique llama.cpp preset"
            )
        settings = items(record(matches[0]["status"])["args"])
        if settings.count("--model") != 1 or settings[-1] == "--model":
            raise ValueError("The llama.cpp preset does not report an artifact")
        artifact = Path(text(settings[settings.index("--model") + 1]))
        with artifact.open("rb") as model:
            if file_digest(model, "sha256").hexdigest() != self.digest:
                raise ValueError(
                    "The local evaluator model digest does not match"
                )

    def decide(self, predicate: object) -> object:
        """Send only the compiled criterion, approved input and actual text slots.

        The model has no tools, Journal connection, labels directory, or
        Target trace. It supplies candidate truth and array indices only.
        """
        request = {
            "model": self.model,
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "decision",
                    "strict": True,
                    "schema": SCHEMA,
                },
            },
            "temperature": 0,
            "max_tokens": 256,
            "store": False,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": predicate_text(predicate)[0],
                },
            ],
        }
        body = json.dumps(request, ensure_ascii=False).encode("utf-8")
        response = self._request("/v1/chat/completions", body)
        choices = items(response["choices"])
        if len(choices) != 1 or response.get("model") != self.model:
            raise ValueError(
                "The evaluator returned a different model or multiple choices"
            )
        choice = record(choices[0])
        if choice.get("finish_reason") != "stop":
            raise ValueError(
                "The evaluator did not finish within its output budget"
            )
        if integer(record(response["usage"])["prompt_tokens"]) > 8192 - 256:
            raise ValueError(
                "The evaluator input exceeds its approved token budget"
            )
        return json.loads(text(record(choice["message"])["content"]))

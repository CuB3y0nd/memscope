"""Local-only bounded provider for independent entailment candidates."""

import http.client
import json
from dataclasses import dataclass

from benchmarks.evaluators.semantic.prompt import (
    MAX_RESPONSE_BYTES,
    SCHEMA,
    SYSTEM,
    predicate_text,
)
from benchmarks.inputs.json_fields import integer, items, record, text


@dataclass(frozen=True)
class OllamaReview:
    """A fixed, installed local model and read deadline for one review run."""

    model: str
    digest: str
    port: int = 11434
    timeout: int = 65

    def _request(
        self, path: str, body: bytes | None = None
    ) -> dict[str, object]:
        """Call the numeric loopback address with no proxy or redirect handling."""
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=self.timeout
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
        models = items(self._request("/api/tags")["models"])
        matches = [
            model["digest"]
            for model in map(record, models)
            if model.get("name") == self.model
        ]
        if matches != [self.digest]:
            raise ValueError("The local evaluator model digest does not match")

    def decide(
        self, criterion: str, actual: tuple[str, ...], evidence: tuple[str, ...]
    ) -> object:
        """Send only the compiled criterion, approved input and actual text slots.

        The model has no tools, Journal connection, labels directory, or
        Target trace. It supplies candidate truth and array indices only.
        """
        request = {
            "model": self.model,
            "stream": False,
            "think": False,
            "keep_alive": 0,
            "format": SCHEMA,
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 256},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": predicate_text(criterion, actual, evidence),
                },
            ],
        }
        body = json.dumps(request, ensure_ascii=False).encode("utf-8")
        response = self._request("/api/chat", body)
        if (
            response.get("done") is not True
            or response.get("done_reason") != "stop"
            or response.get("model") != self.model
        ):
            raise ValueError(
                "The evaluator did not return a complete bounded decision"
            )
        if integer(response["prompt_eval_count"]) > 8192 - 256:
            raise ValueError("The evaluator input could exceed its context")
        return json.loads(text(record(response["message"])["content"]))

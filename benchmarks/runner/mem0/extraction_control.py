"""Supply predeclared extraction replies in a disposable Mem0 workload."""

import json
from dataclasses import dataclass, field
from uuid import uuid4

from benchmark_agent.profile import PROFILE
from memscope_runner.fields import record, text

from benchmarks.runner.gateway import CHAT

_NEW = "\n\n## New Messages\n"
_DATE = "\n\n## Observation Date\n"


@dataclass
class ExtractionControl:
    """Bind controlled results to exact original user updates.

    The original inputs and real Mem0 mutations remain available to normal
    observation. Later calls continue to use the configured provider.
    """

    memories: dict[str, str]
    used: set[str] = field(default_factory=set)

    def reply(self, route: str, request: dict[str, object]) -> bytes | None:
        """Return a native-shaped response only for the declared extraction."""
        if (
            route != CHAT
            or request.get("model") != PROFILE["extraction"]["name"]
        ):
            return None
        messages = request.get("messages")
        if not isinstance(messages, list) or len(messages) != 2:
            return None
        user = record(messages[1])
        if user["role"] != "user":
            return None
        prompt = text(user["content"])
        if prompt.count(_NEW) != 1 or prompt.count(_DATE) != 1:
            return None
        current, delimiter, _ = prompt.partition(_NEW)[2].partition(_DATE)
        if (
            not delimiter
            or not current.startswith("user: ")
            or not current.endswith("\n")
        ):
            return None
        source = current.removeprefix("user: ").removesuffix("\n")
        memory = self.memories.get(source)
        if memory is None:
            return None
        if source in self.used:
            raise ValueError("A declared extraction ran more than once")
        self.used.add(source)
        content = json.dumps({"memory": [{"text": memory}]})
        return json.dumps(
            {
                "id": str(uuid4()),
                "object": "chat.completion",
                "created": 0,
                "model": request["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
            }
        ).encode()

    def verify_commit(self, inventory: dict[str, object]) -> None:
        """Require one matching native record for every declared extraction."""
        values = list(inventory.values())
        if self.used != self.memories.keys() or any(
            values.count(memory) != 1 for memory in self.memories.values()
        ):
            raise ValueError(
                "A declared extraction did not produce one native record"
            )

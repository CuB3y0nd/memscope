"""Supply one predeclared extraction reply in a disposable Mem0 workload."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from benchmark_agent.profile import PROFILE
from memscope_runner.fields import record, text
from memscope_runner.worker import read

from benchmarks.inputs.schema import History
from benchmarks.runner.gateway import CHAT

_NEW = "\n\n## New Messages\n"
_DATE = "\n\n## Observation Date\n"


@dataclass
class ExtractionControl:
    """Bind the controlled result to one exact original user update.

    The original input and real Mem0 mutation remain available to normal
    observation. Later calls continue to use the configured provider.
    """

    source: str
    memory: str
    used: bool = False

    @classmethod
    def load(cls, path: Path, history: History) -> "ExtractionControl":
        """Find the one original update matching the owner-installed digest."""
        artifact = read(path)
        expected = text(artifact["input_sha256"])
        (source,) = [
            message.content
            for session in history.sessions
            for message in session.messages
            if message.original_role == "user"
            and sha256(message.content.encode()).hexdigest() == expected
        ]
        memory = text(artifact["memory"])
        if not memory.strip() or len(memory.encode()) > 4096:
            raise ValueError("Expected a bounded controlled extraction result")
        return cls(source, memory)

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
        if not delimiter or current != f"user: {self.source}\n":
            return None
        if self.used:
            raise ValueError("The declared extraction ran more than once")
        self.used = True
        content = json.dumps({"memory": [{"text": self.memory}]})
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
        """Require exactly one matching native record in the final readback."""
        if not self.used or list(inventory.values()).count(self.memory) != 1:
            raise ValueError(
                "The declared extraction did not produce one native record"
            )

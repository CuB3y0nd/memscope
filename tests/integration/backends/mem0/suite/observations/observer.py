"""Exercise the SDK against a disposable native backend and a local test sink."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from memscope import MemScope
from replay.memory.store import Memory

from benchmarks.inputs.json_fields import items, record

_CONFIG = """
version = 1
journal_url = "http://127.0.0.1:5700"
target = "native-control"
[backends.memory]
id = "native-backend"
token_env = "MEMSCOPE_TEST_BACKEND_GRANT"
adapter = "mem0"
version = "2.2.1"
"""

_EXECUTION = """
[execution]
id = "native-execution"
token_env = "MEMSCOPE_TEST_EXECUTION_GRANT"
"""


@dataclass
class Captured:
    """Frozen evidence collected independently while the SDK runs native calls."""

    packets: list[dict[str, object]] = field(default_factory=list)
    drained: bool = False

    @property
    def observations(self) -> list[dict[str, object]]:
        """Read queued observations after delivery has drained."""
        return [
            record(event)
            for packet in self.packets
            for event in items(packet["events"])
        ]

    @property
    def gaps(self) -> list[dict[str, object]]:
        """Read gaps separately from native return and commit evidence."""
        return [
            record(gap)
            for packet in self.packets
            for gap in items(packet.get("gaps", []))
        ]

    def send(self, body: bytes) -> bool:
        """Acknowledge an original delivery batch in memory."""
        self.packets.append(record(json.loads(body)))
        return True


@contextmanager
def observe_native(store: Memory) -> Iterator[Captured]:
    """Observe the disposable store through the public SDK instance seam."""
    with observe_target(store, execution=False) as (_, captured):
        yield captured


@contextmanager
def observe_target(
    store: Memory, *, execution: bool
) -> Iterator[tuple[MemScope, Captured]]:
    """Exercise native and optional authenticated task capture with one SDK."""
    captured = Captured()
    with TemporaryDirectory(prefix="memscope-native-credentials-") as directory:
        config = Path(directory, "memscope-sdk.toml")
        config.write_text(
            _CONFIG + (_EXECUTION if execution else ""), encoding="utf-8"
        )
        with (
            patch.dict(
                "os.environ",
                {
                    "MEMSCOPE_CONFIG": str(config),
                    "MEMSCOPE_TEST_BACKEND_GRANT": "fixture-grant-for-native-controls",
                    "MEMSCOPE_TEST_EXECUTION_GRANT": "fixture-grant-for-native-execution",
                },
            ),
            patch("memscope.client.http_delivery", return_value=captured.send),
        ):
            sdk = MemScope()
            assert sdk.instrument(store) is store
            assert sdk.source_of(store) == "native-backend", sdk.issues
        try:
            yield sdk, captured
        finally:
            completions = sdk.finish()
            expected = (
                {"native-backend", "native-execution"}
                if execution
                else {"native-backend"}
            )
            captured.drained = completions.keys() == expected and all(
                completion is not None and completion.delivery == "drained"
                for completion in completions.values()
            )

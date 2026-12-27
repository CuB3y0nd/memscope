"""Exercise the SDK against a disposable native backend and a local test sink."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from unittest.mock import patch

from benchmark_agent.memory.store import Memory
from memscope import MemScope
from memscope.configuration import (
    BackendSource,
    Connection,
    ExecutionSource,
    RevisionScope,
    Source,
)
from memscope_runner.fields import items, record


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
    store: Memory,
    *,
    execution: bool,
    revision_scope: RevisionScope | None = None,
    capture_request: bool = False,
) -> Iterator[tuple[MemScope, Captured]]:
    """Exercise native and optional authenticated task capture with one SDK."""
    captured = Captured()
    approved = Connection(
        BackendSource(
            Source("native-backend", "b" * 30), "mem0", "2.2.1", revision_scope
        ),
        ExecutionSource(
            Source("native-execution", "e" * 30),
            capture_request=capture_request,
        )
        if execution
        else None,
    )
    with (
        patch("memscope.client.connect", return_value=approved),
        patch("memscope.client.http_delivery", return_value=captured.send),
    ):
        sdk = MemScope(url="http://127.0.0.1:5700", token="a" * 30)
        assert sdk.instrument(store) is store
        assert sdk.wait_until_ready(2), sdk.issues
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

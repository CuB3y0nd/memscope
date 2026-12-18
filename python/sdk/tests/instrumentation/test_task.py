"""Observe the actual task boundary and preserve native return behavior."""

import json
from collections.abc import Iterator
from typing import cast

import pytest
from memscope import MemScope


def test_real_task_return_and_unknown_session(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Capture the true entry and result without inventing a session."""
    sdk, events = recorded

    @sdk.task
    def handle(request: str) -> str:
        return request

    assert handle("materialized") == "materialized"
    sdk.finish()
    assert [event["session_id"] for event in events] == [None, None]
    assert [event["payload"] for event in events] == [
        {"kind": "task_started", "input": {"status": "not_captured"}},
        {
            "kind": "task_result",
            "outcome": "completed",
            "output": "materialized",
        },
    ]
    assert events[0]["run_id"] == events[1]["run_id"]


def test_nested_async_task_propagates_cancellation(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Preserve the original cancellation and record the actual root once."""
    import asyncio

    sdk, events = recorded
    original = asyncio.CancelledError("original cancellation")

    @sdk.task
    async def nested() -> None:
        raise original

    @sdk.task
    async def outer() -> None:
        await nested()

    with pytest.raises(asyncio.CancelledError) as raised:
        asyncio.run(outer())
    assert raised.value is original
    sdk.finish()
    assert [event["payload"] for event in events] == [
        {"kind": "task_started", "input": {"status": "not_captured"}},
        {"kind": "task_result", "outcome": "cancelled", "output": None},
    ]


def test_one_explicit_boundary_can_be_reused_inside_and_across_tasks(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Keep a separate owner token for each actual root and nested entry."""
    import asyncio

    sdk, events = recorded
    boundary = sdk.task(session_id="session")

    async def exercise() -> None:
        ready = asyncio.Event()
        entered: list[str] = []

        async def call(output: str) -> None:
            with boundary as scope:
                assert scope.run_id is not None
                entered.append(scope.run_id)
                with boundary as nested:
                    assert nested is scope
                if len(entered) == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), 1)
                scope.record_result(output)

        await asyncio.gather(call("left"), call("right"))
        assert len(set(entered)) == 2

    asyncio.run(exercise())
    sdk.finish()
    assert len({event["run_id"] for event in events}) == 2
    assert {event["run_id"] for event in events[:2]} == {
        event["run_id"] for event in events[2:]
    }
    assert {
        json.dumps(event["payload"], sort_keys=True) for event in events[2:]
    } == {
        json.dumps(
            {"kind": "task_result", "outcome": "completed", "output": output},
            sort_keys=True,
        )
        for output in ("left", "right")
    }


def test_lazy_return_keeps_original_result_and_never_runs_the_output_selector(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Avoid claiming an application completed before its lazy result was used."""
    sdk, events = recorded
    produced: list[str] = []
    selection: list[object] = []

    def generate() -> Iterator[str]:
        produced.append("value")
        yield produced[-1]

    original = generate()

    def output(result: object) -> object:
        selection.append(result)
        raise AssertionError("SDK tried to read a lazy output")

    @sdk.task(output=output)
    def task() -> Iterator[str]:
        return original

    assert task() is original
    assert produced == []
    assert selection == []
    sdk.finish()
    assert [event["payload"] for event in events] == [
        {"kind": "task_started", "input": {"status": "not_captured"}}
    ]
    assert list(original) == ["value"]


def test_lazy_proxy_is_never_introspected(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Return the original object without evaluating application properties."""
    import asyncio

    sdk, events = recorded

    accesses: list[str] = []

    class LazyType(type):
        def __getattribute__(self, name: str) -> object:
            accesses.append(name)
            raise asyncio.CancelledError(name)

    class Proxy(metaclass=LazyType):
        def __getattribute__(self, name: str) -> object:
            raise RuntimeError(name)

    value = Proxy()

    @sdk.task
    def handle() -> object:
        return value

    @sdk.task
    async def query() -> object:
        return value

    assert handle() is value
    assert asyncio.run(query()) is value
    assert accesses == []
    sdk.finish()
    assert [
        cast("dict[str, object]", e["payload"]).get("outcome")
        for e in events
        if cast("dict[str, object]", e["payload"])["kind"] == "task_result"
    ] == ["completed", "completed"]

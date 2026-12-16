"""Check the pinned Mem0 text envelope without guessing speaker boundaries."""

import json
from collections.abc import Iterable, Mapping

from benchmarks.inputs.json_fields import items, record, text


def data_prompt(request: bytes | str) -> str:
    """Return the sole data message from the submitted extraction request."""
    messages = items(record(json.loads(request))["messages"])
    (prompt,) = [
        text(message["content"])
        for message in map(record, messages)
        if message["role"] == "user"
    ]
    return prompt


def split_prompt(prompt: str) -> tuple[str, str, str]:
    """Return prior context, new turns and the date suffix at unique boundaries."""
    start, end = "## New Messages\n", "\n\n## Observation Date\n"
    if prompt.count(start) != 1 or prompt.count(end) != 1:
        raise ValueError("Ambiguous extraction message boundaries")
    previous, _, body = prompt.partition(start)
    observed, marker, dates = body.partition(end)
    if not marker:
        raise ValueError("Reversed extraction message boundaries")
    return previous, observed, dates


def render_messages(turns: Iterable[Mapping[str, object]]) -> str:
    """Render the original ordered turns exactly as the extraction saw them."""
    return "".join(
        f"{text(turn['role'])}: {text(turn['content'])}\n" for turn in turns
    )


def matches_date(dates: str, day: str) -> bool:
    """Require both dates in this provider profile to match the input day."""
    return (
        dates.partition("\n\n# Output:")[0]
        == f"{day}\n\n## Current Date\n{day}"
    )

"""Supply historical session dates to the pinned Mem0 extraction client."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from importlib.metadata import version
from typing import Protocol

_MEM0_WITHOUT_OBSERVATION_DATE = "2.2.1"
_DATE_FIELDS = re.compile(
    r"\n\n## Observation Date\n(?P<observed>\d{4}-\d{2}-\d{2})"
    r"\n\n## Current Date\n(?P<current>\d{4}-\d{2}-\d{2})\n\n# Output:\Z"
)


def extraction_day(content: str) -> str | None:
    """Read the pinned native calendar field from a captured extraction."""
    fields = _DATE_FIELDS.search(content)
    if fields is None:
        return None
    observed = fields["observed"]
    if observed != fields["current"]:
        raise ValueError(
            "The native extraction has conflicting calendar fields"
        )
    return date.fromisoformat(observed).isoformat()


class ExtractionClient(Protocol):
    """The reference backend's text extraction entry point."""

    def generate_response(
        self, messages: list[dict[str, str]], **options: object
    ) -> str:
        """Return the native completion for the supplied messages and options."""


@contextmanager
def historical_observation(
    client: ExtractionClient, day: date | None
) -> Iterator[None]:
    """Supply the source calendar day at the pinned extraction boundary.

    Args:
        client: Extraction client dedicated to the disposable reference Target.
        day: Calendar day from the prepared session if the source supplied it.

    Yields:
        Control for the native add. Only the two validated prompt date fields
        are changed and the method is restored on exit. With no source date
        the native request is used as supplied.

    Raises:
        RuntimeError: If the installed Mem0 version needs requalification.
        ValueError: If a dated extraction reaches an unexpected prompt shape.
    """
    if day is None:
        yield
        return
    installed = version("mem0ai")
    if installed != _MEM0_WITHOUT_OBSERVATION_DATE:
        raise RuntimeError(
            f"Mem0 {installed} requires requalification. Verify native observation "
            "date support and remove the historical date workaround when supported."
        )

    native = client.generate_response
    original_override = vars(client).get("generate_response")

    def extract(messages: list[dict[str, str]], **options: object) -> str:
        """Replace the two validated date fields before the native call."""
        if len(messages) != 2 or messages[-1].get("role") != "user":
            raise ValueError("Unexpected Mem0 observation date request")
        content = messages[-1]["content"]
        fields = _DATE_FIELDS.search(content)
        if fields is None or fields["observed"] != fields["current"]:
            raise ValueError("Unexpected Mem0 observation date fields")
        observed, observed_end = fields.span("observed")
        current, current_end = fields.span("current")
        reference_date = day.isoformat()
        user = {
            **messages[-1],
            "content": (
                content[:observed]
                + reference_date
                + content[observed_end:current]
                + reference_date
                + content[current_end:]
            ),
        }
        return native([messages[0], user], **options)

    # Mem0 #4963 leaves the template's observation date set to the processing day.
    # Replace that field at the existing call on this disposable backend instance.
    client.generate_response = extract  # type: ignore[method-assign]
    try:
        yield
    finally:
        if original_override is None:
            del client.generate_response
        else:
            client.generate_response = original_override  # type: ignore[method-assign]

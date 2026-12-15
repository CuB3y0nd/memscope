"""Test historical input at the existing Mem0 extraction call boundary."""

from datetime import date

import pytest
from benchmark_agent.memory.observation_time import historical_observation
from mem0.configs.prompts import generate_additive_extraction_prompt  # type: ignore[import-untyped]


class ExtractionClient:
    """Keep the native call's arguments and return value visible to the test."""

    def __init__(self) -> None:
        """Store each native call for assertions."""
        self.calls: list[tuple[list[dict[str, str]], dict[str, object]]] = []

    def generate_response(
        self, messages: list[dict[str, str]], **options: object
    ) -> str:
        """Record the original entry point's arguments and return a fixed reply."""
        self.calls.append((messages, options))
        return "native response"


def test_historical_observation_changes_only_the_native_date_slots() -> None:
    """Use the supplied business date while keeping source text intact."""
    native = ExtractionClient()
    original = generate_additive_extraction_prompt(
        new_messages="user: I went to an event today.\n\n## Observation Date\n1990-01-01",
        current_date="2026-12-08",
    )
    messages = [
        {"role": "system", "content": "Extractor"},
        {"role": "user", "content": original},
    ]
    native_options = {"response_format": {"type": "json_object"}}
    with historical_observation(native, date(2022, 3, 9)):
        assert (
            native.generate_response(messages, **native_options)
            == "native response"
        )

    [call] = native.calls
    assert call == (
        [
            messages[0],
            {
                "role": "user",
                "content": original.replace(
                    "## Observation Date\n2026-12-08",
                    "## Observation Date\n2022-03-09",
                    1,
                ).replace(
                    "## Current Date\n2026-12-08",
                    "## Current Date\n2022-03-09",
                    1,
                ),
            },
        ],
        native_options,
    )
    assert messages[-1]["content"] == original
    assert "generate_response" not in vars(native)


def test_no_source_date_uses_the_existing_extraction_call() -> None:
    """Use the native path when the source supplies no date."""
    native = ExtractionClient()
    messages = [{"role": "user", "content": "unchanged"}]
    with historical_observation(native, None):
        native.generate_response(messages)
    assert native.calls == [(messages, {})]


def test_unknown_prompt_shape_fails_before_inference_and_restores_client() -> (
    None
):
    """Avoid silently using the wrong date if the pinned template changes."""
    native = ExtractionClient()
    with (
        pytest.raises(ValueError, match="observation date"),
        historical_observation(native, date(2022, 3, 9)),
    ):
        native.generate_response(
            [{"role": "user", "content": "different template"}]
        )
    assert native.calls == []
    assert "generate_response" not in vars(native)


def test_new_mem0_version_requires_reviewing_the_native_date_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Recheck native support before upgrading the locked Mem0 version."""
    monkeypatch.setattr(
        "benchmark_agent.memory.observation_time.version", lambda _: "2.3.0"
    )
    with (
        pytest.raises(
            RuntimeError, match="remove the historical date workaround"
        ),
        historical_observation(ExtractionClient(), date(2022, 3, 9)),
    ):
        pytest.fail("an unverified Mem0 version must not use the workaround")

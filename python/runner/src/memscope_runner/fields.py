"""Validate JSON fields at Worker and application boundaries."""


def record(value: object) -> dict[str, object]:
    """Require a JSON object."""
    if not isinstance(value, dict) or not all(
        isinstance(key, str) for key in value
    ):
        raise ValueError("Expected a JSON object")
    return value


def items(value: object) -> list[object]:
    """Require a JSON array."""
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return value


def text(value: object) -> str:
    """Require JSON text without coercing other values."""
    if not isinstance(value, str):
        raise ValueError("Expected JSON text")
    return value


def optional_text(value: object) -> str | None:
    """Preserve an absent source field."""
    return None if value is None else text(value)


def integer(value: object) -> int:
    """Require a non-boolean JSON integer."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected a JSON integer")
    return value

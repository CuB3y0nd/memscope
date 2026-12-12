"""Exercise computation through the same closed operation used by the model."""

import pytest
from replay.tools.calculator import CalculationError, calculate


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"operation": "add", "values": [0.1, 0.2]}, "0.3"),
        ({"operation": "subtract", "values": [2, 5]}, "-3"),
        ({"operation": "multiply", "values": [2, -3]}, "-6"),
        ({"operation": "divide", "values": [10, 4]}, "2.5"),
        ({"operation": "sum", "values": [1, 2, 3]}, "6"),
        ({"operation": "mean", "values": [1, 2, 3]}, "2"),
        (
            {
                "operation": "days_between",
                "start": "2024-02-28",
                "end": "2024-03-01",
            },
            "2",
        ),
    ],
)
def test_closed_operations(arguments: dict[str, object], expected: str) -> None:
    """Return bounded deterministic results from explicit inputs."""
    assert calculate(arguments) == expected


@pytest.mark.parametrize(
    "arguments",
    [
        {"operation": "bash", "command": "cat /etc/passwd"},
        {"operation": "add", "values": [1, 2], "extra": 3},
        {"operation": "add", "values": [1, True]},
        {"operation": "divide", "values": [1, 0]},
        {"operation": "sum", "values": [0] * 33},
        {"operation": "multiply", "values": [10**12, 10**12]},
        {"operation": "mean", "values": [float("inf")]},
        {"operation": "days_between", "start": "today", "end": "2030-01-01"},
    ],
)
def test_invalid_or_unbounded_input_fails(arguments: dict[str, object]) -> None:
    """Reject unexpected fields, invalid computations and implicit time."""
    with pytest.raises(CalculationError):
        calculate(arguments)

"""Evaluate bounded arithmetic and explicit calendar differences."""

from datetime import date
from decimal import Context, Decimal, DecimalException, localcontext
from operator import add, mul, sub, truediv

CALCULATOR = {
    "type": "function",
    "function": {
        "name": "calculate",
        "description": (
            "Compute arithmetic from supplied numbers or signed calendar days "
            "between two explicit ISO dates (end minus start)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": [
                        "add",
                        "subtract",
                        "multiply",
                        "divide",
                        "sum",
                        "mean",
                        "days_between",
                    ],
                },
                "values": {"type": "array", "items": {"type": "number"}},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
            "required": ["operation"],
            "additionalProperties": False,
        },
    },
}

_BINARY = {"add": add, "subtract": sub, "multiply": mul, "divide": truediv}
_DECIMALS = Context(prec=24)
_MAX_VALUE = Decimal("1e12")
_MIN_VALUE = Decimal("1e-24")
_MAX_VALUES = 32


class CalculationError(ValueError):
    """A request cannot be computed within the calculator contract."""


def calculate(arguments: dict[str, object]) -> str:
    """Return the exact bounded decimal or day count for one known operation.

    Division and mean use 24 significant digits. Every numeric argument
    and intermediate value is checked before the result leaves the tool.

    Args:
        arguments: Materialized fields from an actual model tool request.

    Returns:
        Plain decimal text with no scientific notation.

    Raises:
        CalculationError: The shape, operation, date, or numeric value is
            invalid, or an intermediate result exceeds the supported bounds.
    """
    operation = arguments.get("operation")
    if operation == "days_between":
        if set(arguments) != {"operation", "start", "end"}:
            raise CalculationError("Provide both explicit calendar dates")
        return str((_date(arguments["end"]) - _date(arguments["start"])).days)
    if not isinstance(operation, str) or set(arguments) != {
        "operation",
        "values",
    }:
        raise CalculationError("Provide an operation and its numeric values")
    values = arguments["values"]
    if not isinstance(values, list) or not 1 <= len(values) <= _MAX_VALUES:
        raise CalculationError("Provide between one and 32 numeric values")
    try:
        with localcontext(_DECIMALS):
            numbers = [_number(value) for value in values]
            if operation in _BINARY and len(numbers) == 2:
                result = _bounded(_BINARY[operation](*numbers))
            elif operation in {"sum", "mean"}:
                result = Decimal(0)
                for number in numbers:
                    result = _bounded(result + number)
                if operation == "mean":
                    result = _bounded(result / Decimal(len(numbers)))
            else:
                raise CalculationError("Unsupported operation or value count")
            return format(result.normalize(), "f") if result else "0"
    except DecimalException as error:
        raise CalculationError("Invalid numeric calculation") from error


def _number(value: object) -> Decimal:
    """Accept materialized JSON numbers without coercing strings or Booleans."""
    if type(value) not in (int, float):
        raise CalculationError("Expected numeric values")
    return _bounded(Decimal(str(value)))


def _bounded(value: Decimal) -> Decimal:
    """Check magnitude and lower nonzero precision for bounded results."""
    if not value.is_finite() or abs(value) > _MAX_VALUE:
        raise CalculationError("Numeric value exceeds the calculation bounds")
    if value and abs(value) < _MIN_VALUE:
        raise CalculationError(
            "Numeric value exceeds the calculation precision"
        )
    return value


def _date(value: object) -> date:
    """Parse only an explicit canonical calendar date."""
    if not isinstance(value, str) or len(value) != 10:
        raise CalculationError("Expected a calendar date in YYYY-MM-DD format")
    try:
        result = date.fromisoformat(value)
    except ValueError as error:
        raise CalculationError("Invalid calendar date") from error
    if result.isoformat() != value:
        raise CalculationError("Expected a calendar date in YYYY-MM-DD format")
    return result

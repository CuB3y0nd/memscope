"""Keep semantic candidates scoped to immutable evidence slots."""

from benchmarks.inputs.json_fields import integer, items, record


def check_witnesses(response: object, slots: int) -> tuple[str, list[int]]:
    """Validate the method's candidate truth and indices into actual input."""
    decision = record(response)
    if set(decision) != {"verdict", "witnesses"}:
        raise ValueError("Unexpected semantic response fields")
    verdict = decision["verdict"]
    if not isinstance(verdict, str) or verdict not in (
        "supported",
        "unsupported",
        "inconclusive",
    ):
        raise ValueError("Invalid semantic verdict")
    try:
        positions = list(map(integer, items(decision["witnesses"])))
    except ValueError as error:
        raise ValueError("Invalid witness positions") from error
    if (
        len(set(positions)) != len(positions)
        or any(not 0 <= position < slots for position in positions)
        or bool(positions) != (verdict == "supported" and slots > 0)
    ):
        raise ValueError("Invalid witness selection for the semantic verdict")
    return verdict, positions

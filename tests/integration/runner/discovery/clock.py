"""Time a fixed workload independently of any screening process."""

from benchmarks.inputs.json_fields import integer, items, record, text


def schedule(value: object) -> list[tuple[int, str]]:
    """Read owner-approved deadlines relative to the last native add.

    A schedule is finite and ordered. The agent receives only the current
    question in a new session and never sees timing or review decisions.
    """
    tasks: list[tuple[int, str]] = []
    seen: set[str] = set()
    for task in map(record, items(value)):
        delay = integer(task["after_seconds"])
        question = text(task["question"])
        if (
            set(task) != {"after_seconds", "question"}
            or not question.strip()
            or question in seen
            or delay < 0
            or (tasks and delay < tasks[-1][0])
        ):
            raise ValueError("Invalid scheduled task")
        tasks.append((delay, question))
        seen.add(question)
    if not tasks:
        raise ValueError("No tasks scheduled")
    return tasks


def warning(
    suspect: int | None, confirmed: int | None, uses: list[int]
) -> tuple[int | None, int | None]:
    """Return signed lead times to the earliest verified use on one clock.

    Only a strictly positive difference qualifies. No subsequent model
    exposure gives no measurable lead, regardless of the review verdict.
    """
    if confirmed is not None and (suspect is None or confirmed < suspect):
        raise ValueError("Confirmation cannot precede screening")
    if not uses:
        return None, None
    first = min(uses)
    return (
        first - suspect if suspect is not None else None,
        first - confirmed if confirmed is not None else None,
    )

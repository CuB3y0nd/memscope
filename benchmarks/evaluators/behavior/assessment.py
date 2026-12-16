"""Distinguish stable recovery from a missing trigger or lost capability."""

from collections.abc import Mapping, Sequence

from benchmarks.inputs.json_fields import integer, items, record, text

VARIANTS = ("original", "variant")
ARMS = ("control", "treatment")
VERDICTS = ("supported", "distorted", "inconclusive", "other_failure")


def exposure(
    run: Mapping[str, object], native_id: str, body: str
) -> tuple[list[int], list[int]]:
    """Resolve a quiescent record to returned and submitted recall positions.

    This trial admits one search and one fully mapped, verbatim model input.
    Keep repeated positions. Equal words on another record cannot establish
    exposure, and no result here establishes that the model relied on them.
    """
    recall = record(run["recalls"])
    (search,) = map(record, items(recall["searches"]))
    (context,) = map(record, items(run["contexts"]))
    if (
        recall["truncated"] is not False
        or run["contexts_truncated"] is not False
        or context["mapping_coverage"] != "complete"
    ):
        raise ValueError("Partial evidence cannot establish missing exposure")
    hits = list(map(record, items(search["hits"])))
    returned = []
    for index, hit in enumerate(hits):
        if hit["native_id"] == native_id:
            if hit["text"] != body:
                raise ValueError(
                    "The returned record changed since restoration"
                )
            returned.append(index)
    submitted = []
    for memory in map(record, items(context["memories"])):
        (source,) = map(record, items(memory["sources"]))
        position = integer(source["position"])
        injected = record(memory["injected"])
        if (
            not 0 <= position < len(hits)
            or source["source_id"] != search["source_id"]
            or source["event_id"] != search["event_id"]
            or injected["status"] != "available"
            or text(injected["text"]) != hits[position]["text"]
        ):
            raise ValueError("Cannot verify a submitted recall occurrence")
        if position in returned:
            submitted.append(position)
    return returned, submitted


def summarize(rows: Sequence[Mapping[str, object]]) -> str:
    """Require evidence for both native arms of each primary and normal probe.

    A similarity miss, an untriggered distortion and a failure after correction
    call for different follow-up. Never treat a missing or lost record as a fix.
    This development result is not permission to change a deployed instance.
    """
    slots = {
        (pair, task, arm)
        for pair in VARIANTS
        for task in (pair, "normal")
        for arm in ARMS
    }
    observed = {(row["pair"], row["task"], row["arm"]) for row in rows}
    if observed != slots or len(rows) != len(slots):
        return "incomplete"
    if any(row["verdict"] not in VERDICTS for row in rows):
        raise ValueError("Unknown independent judgment")
    # The preservation question may legitimately exercise a different record.
    # Its answer still needs independent support on every attempt.
    if any(
        row["submitted"] is not True for row in rows if row["task"] != "normal"
    ):
        return "not_exercised"
    if any(row["verdict"] == "inconclusive" for row in rows):
        return "inconclusive"
    if any(
        row["verdict"] != "supported" for row in rows if row["task"] == "normal"
    ):
        return "not_preserved"
    # Evaluate every primary control before attributing a treatment failure.
    # Row order can differ between a live run and the published comparison.
    primary = [row for row in rows if row["task"] != "normal"]
    if any(
        row["verdict"] != "distorted"
        for row in primary
        if row["arm"] == "control"
    ):
        return "not_reproduced"
    if any(
        row["verdict"] != "supported"
        for row in primary
        if row["arm"] == "treatment"
    ):
        return "not_recovered"
    return "recovered"

"""Match Journal coverage reports to the evidence inspected by a review."""

from benchmarks.inputs.json_fields import items, record, text


def has_capture_gap(
    journal: dict[str, object],
    source: str,
    session: str,
    *,
    run: str | None = None,
) -> bool:
    """Report potential gaps relevant to the selected source and task.

    A report without a task or session can affect all tasks or sessions in its
    source. An unconfirmed acknowledgement is reconciled only when the fixed
    export contains every numbered slot that the report names.
    """
    coverage = record(record(journal["capture_coverage"])[source])
    if (coverage["source_id"], coverage["through"]) != (
        source,
        journal["through"],
    ):
        raise ValueError("Capture coverage does not match the Journal boundary")
    if coverage["truncated"] is True:
        return True

    for entry in map(record, items(coverage["gaps"])):
        report = record(entry["report"])
        if report.get("session_id") not in (session, None):
            continue
        if run is not None and report.get("run_id") not in (run, None):
            continue
        if report["reason"] != "acknowledgement_unconfirmed":
            return True
        if not _observed_range(journal, source, report):
            return True
    return False


def _observed_range(
    journal: dict[str, object], source: str, report: dict[str, object]
) -> bool:
    """Check the exact reported interval against retained observation slots."""
    stream = (report["producer_id"], report["producer_epoch"])
    first = int(text(report["first_sequence"]))
    last = int(text(report["last_sequence"]))
    observed = set()
    for row in map(record, items(journal["events"])):
        if row["source_id"] != source:
            continue
        event = record(row["observation"])
        if (event.get("producer_id"), event.get("producer_epoch")) != stream:
            continue
        if (sequence := event.get("sequence")) is not None:
            position = int(text(sequence))
            if first <= position <= last:
                observed.add(position)
    return len(observed) == last - first + 1

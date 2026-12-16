"""Require finite delivery from both sources of an observed application."""

from pathlib import Path

from benchmarks.inputs.json_fields import items, record, text
from runner.probes.plan import read


def delivered_journal(directory: Path) -> dict[str, object]:
    """Confirm the stopped app's two delivery reports against its Journal.

    The owner imports unnumbered snapshot observations after the attempt.
    Only the app's numbered events can fulfill its finite delivery claims.
    The check does not establish global production coverage.
    """
    journal = read(directory / "journal.json")
    ending = read(directory / "capture-completion.json")
    reports = record(ending["reports"])
    if (
        ending["issue"] is not None
        or len(reports) != 2
        or set(reports) != set(record(journal["capture_coverage"]))
    ):
        raise ValueError("Missing application capture reports")
    seen: dict[str, list[str]] = {key: [] for key in reports}
    for event in map(record, items(journal["events"])):
        observation = record(event["observation"])
        if record(observation["payload"])["kind"] == "state_observed":
            continue
        source = text(event["source_id"])
        report = record(reports[source])
        if any(
            observation[key] != report[key]
            for key in ("producer_id", "producer_epoch")
        ):
            raise ValueError(
                "Reporter does not match the source of the observation"
            )
        seen[source].append(text(observation["sequence"]))
    for source, slot in seen.items():
        report = record(reports[source])
        if (
            not slot
            or report["delivery"] != "drained"
            or report["earlier_epochs_omitted"] is not False
            or any(
                report[key] != "0"
                for key in ("known_lost", "unconfirmed", "unsettled")
            )
            or report["last_allocated_sequence"] != str(len(slot) - 1)
            or set(slot) != {str(i) for i in range(len(slot))}
        ):
            raise ValueError("Incomplete delivery at the attempt boundary")
    return journal

"""Retain finite SDK delivery evidence for the owner of a benchmark run."""

from dataclasses import asdict

from memscope.capture.completion import ProducerCompletion


def completion_claims(
    completion: dict[str, ProducerCompletion | None],
) -> dict[str, object]:
    """Encode collector counts as exact decimals in retained evidence."""
    claims: dict[str, object] = {}
    for source, report in completion.items():
        claim = asdict(report) if report is not None else None
        if claim is not None and report is not None:
            claim.update(
                known_lost=str(report.known_lost),
                unconfirmed=str(report.unconfirmed),
                unsettled=str(report.unsettled),
            )
        claims[source] = claim
    return claims

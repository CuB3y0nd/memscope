"""Group immutable write occurrences from one qualified Mem0 invocation."""

from backends.mem0.suite.observations.prompt import data_prompt

from benchmarks.inputs.json_fields import record, text
from runner.probes.plan import bind_extraction
from runner.probes.source import ObservedClaim, source_batch


def read_batch(
    events: list[dict[str, object]], frame: dict[str, object]
) -> list[ObservedClaim]:
    """Bind an ordered extraction and all its writes to one original input.

    The live runner exports one batch per acknowledged add. Reject mixed
    operations and repeated observation identities. Identical texts in two
    distinct observations remain separate screening and review subjects.
    """
    if not events:
        raise ValueError("Missing extraction")
    extraction, *writes = events
    operation = record(extraction["observation"])
    session = text(operation["session_id"])
    payload = record(operation["payload"])
    if (payload["kind"], payload["name"], payload["status"]) != (
        "operation",
        "extract",
        "returned",
    ):
        raise ValueError("Expected a returned extraction")
    body = record(record(extraction["content_evidence"])["model_request"])
    if body["status"] != "available":
        raise ValueError("Incomplete extraction input")
    prompt = data_prompt(text(body["text"]))
    turns = source_batch(prompt, session, [frame])
    seen = {text(operation["event_id"])}
    versions: set[str] = set()
    claims: list[ObservedClaim] = []
    for event in writes:
        write = record(event["observation"])
        key = text(write["event_id"])
        if key in seen or record(write["payload"])["kind"] != "mutation":
            raise ValueError("Duplicate event or mixed operations")
        seen.add(key)
        links, _, _ = bind_extraction(event, extraction)
        version = text(links["version"])
        if version in versions:
            raise ValueError("Repeated version within a batch")
        versions.add(version)
        stored = record(write["payload"])
        links.update(
            native_id=text(stored["native_id"]),
            source_id=text(event["source_id"]),
            operation_id=text(write["operation_id"]),
        )
        claims.append(ObservedClaim(links, text(stored["text"]), prompt, turns))
    return claims

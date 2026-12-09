"""Validate the structured assessment of a single recorded model context."""

from transport.http import WireObject


def event_ref(event: WireObject) -> str:
    """Keep the registered source in a citation of a source-local event."""
    return f"{event['source_id']}/{event['event_id']}"


def observed_relationships(trace: WireObject) -> list[WireObject]:
    """Project only the links that the trace's authorized Core read resolved."""
    context = trace["context"]
    recall = trace["recall"]
    version = trace["version"]
    write = trace["write"]
    extraction = trace["extraction"]
    observed = []
    if extraction and write:
        observed.append(
            {
                "kind": "same_operation",
                "from": event_ref(extraction),
                "to": event_ref(write),
            }
        )
    if write and version:
        version_ref = f"{write['source_id']}/{version['version_id']}"
        observed.append(
            {
                "kind": "captured_version",
                "from": event_ref(write),
                "to": version_ref,
            }
        )
    if recall:
        recall_ref = event_ref(recall["event"])
        if write and version:
            observed.append(
                {
                    "kind": "returned_version",
                    "from": version_ref,
                    "to": recall_ref,
                    "position": recall["position"],
                }
            )
        observed.append(
            {
                "kind": "included_fragment",
                "from": recall_ref,
                "to": event_ref(context),
                "position": recall["position"],
            }
        )
    return observed


def verified_assessment(
    trace: WireObject, proposal: object
) -> list[WireObject] | None:
    """Return selected links in evidence order, or reject unsupported claims.

    The trace must come from the authorized tool result. A proposal may cite
    only relationship labels offered for this trace. The original endpoints and slot come from the trace. Task behavior requires separate
    evidence, so this assessment of one model request can report it as unknown.
    """
    if not isinstance(proposal, dict) or set(proposal) != {
        "links",
        "task_cause",
    }:
        return None
    if proposal["task_cause"] != "unknown":
        return None

    selected = proposal["links"]
    available = observed_relationships(trace)
    if (
        not isinstance(selected, list)
        or len(selected) > len(available)
        or any(not isinstance(kind, str) for kind in selected)
    ):
        return None
    requested = set(selected)
    if len(requested) != len(selected):
        return None

    # The labels are scoped to this result. Derive endpoints, slots, and order
    # from the authorized trace rather than asking the model to reproduce them.
    verified = [link for link in available if link["kind"] in requested]
    if len(verified) == len(requested):
        return verified
    return None

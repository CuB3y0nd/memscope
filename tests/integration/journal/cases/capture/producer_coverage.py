"""Check numbered capture and source coverage at the HTTP boundary."""

import json
import uuid
from urllib.parse import urlencode

from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)


def identifier() -> str:
    """Return an independent producer, epoch, event, or report identifier."""
    return str(uuid.uuid4())


def smoke() -> None:
    """Exercise open tails, late evidence, rejected overlaps, and scoped retry."""
    producer = identifier()
    epoch = identifier()
    template = json.loads(FIXTURE.read_text())["events"][0]
    template["payload"].pop("native_write")

    def observation(number: str, *, use_epoch: str = epoch) -> WireObject:
        """Allocate an actual fixture slot in the specified epoch."""
        return {
            **template,
            "event_id": identifier(),
            "producer_id": producer,
            "producer_epoch": use_epoch,
            "sequence": number,
        }

    def gap(first: str, last: str, reason: str) -> WireObject:
        """Describe a producer report with independently fixed endpoints."""
        return {
            "gap_id": identifier(),
            "producer_id": producer,
            "producer_epoch": epoch,
            "first_sequence": first,
            "last_sequence": last,
            "reason": reason,
        }

    def ingest(
        events: list[WireObject],
        gaps: list[WireObject],
        status: int = 200,
        token: str = INGEST_TOKEN,
    ) -> object:
        """Keep the receipt and the separately reported gaps in one request."""
        return request(
            "events",
            status,
            token=token,
            body={"schema_version": 1, "events": events, "gaps": gaps},
        )

    query = urlencode(
        {
            "producer_id": producer,
            "producer_epoch": epoch,
            "first_sequence": "0",
            "last_sequence": "3",
        }
    )
    path = f"sources/{SOURCE_ID}/coverage?{query}"
    request(path, 401, token=INGEST_TOKEN)
    request(
        f"sources/{SOURCE_ID}/coverage?producer_id={producer}",
        400,
        token=READ_TOKEN,
    )
    request("sources/absent/coverage", 404, token=READ_TOKEN)
    empty = request(path, token=READ_TOKEN)
    assert empty["status"] == "unknown" and empty["gaps"] == []

    zero = observation("0")
    two = observation("2")
    result = ingest([zero, two], [])
    assert ingest([zero, two], []) == result
    open_scope = request(path, token=READ_TOKEN)
    assert open_scope["status"] == "unknown" and open_scope["gaps"] == []
    ingest([observation("2")], [], 409)
    ingest([observation("00")], [], 422)
    ingest([observation("9223372036854775808")], [], 422)
    ingest([observation("0") | {"producer_epoch": None}], [], 400)
    ingest([], [gap("2", "1", "queue_full")], 400)

    reported = gap("1", "1", "queue_full")
    with_drop = observation("3")
    receipt = ingest([with_drop], [reported])
    assert ingest([with_drop], [reported]) == receipt
    partial = request(path, token=READ_TOKEN)
    assert partial["status"] == "partial"
    assert [entry["report"] for entry in partial["gaps"]] == [reported]
    assert partial["through"] == partial["gaps"][0]["position"]
    historical = request(
        f"{path}&through={open_scope['through']}", token=READ_TOKEN
    )
    assert historical == open_scope
    ingest([observation("1")], [], 409)
    ingest([], [{**reported, "reason": "capture_failed"}], 409)

    # A conflicting report rolls back other observations submitted with it.
    single = observation("4")
    ingest([single], [gap("2", "2", "queue_full")], 409)
    request(f"events/{SOURCE_ID}/{single['event_id']}", 404, token=READ_TOKEN)

    # A lost acknowledgement is not proof that a stored event was lost.
    unconfirmed = gap("2", "2", "acknowledgement_unconfirmed")
    assert ingest([], [unconfirmed]) == []
    attempt = request(
        f"sources/{SOURCE_ID}/coverage?{query.replace('first_sequence=0', 'first_sequence=2')}",
        token=READ_TOKEN,
    )
    assert attempt["status"] == "unknown"
    assert [entry["report"] for entry in attempt["gaps"]] == [unconfirmed]

    # A registered producer of another role cannot write using the wrong token.
    ingest([observation("0", use_epoch=identifier())], [], 401, EXECUTION_TOKEN)
    isolated = request(
        f"sources/{EXECUTION_SOURCE}/coverage?{query}", token=READ_TOKEN
    )
    assert isolated["status"] == "unknown" and isolated["gaps"] == []

    # A new epoch starts its own sequence space and cannot inherit the old gaps.
    restarted = identifier()
    ingest([observation("2", use_epoch=restarted)], [])
    ingest([observation("0", use_epoch=restarted)], [])
    ingest([observation("9223372036854775807", use_epoch=restarted)], [])
    new_scope = request(
        f"sources/{SOURCE_ID}/coverage?{query.replace(epoch, restarted)}",
        token=READ_TOKEN,
    )
    assert new_scope["status"] == "unknown" and new_scope["gaps"] == []
    # A large list of uncertain reports cannot hide an earlier definite loss.
    uncertain = [
        gap(str(number), str(number), "acknowledgement_unconfirmed")
        for number in range(10, 42)
    ]
    assert ingest([], uncertain) == []
    ingest([], [*uncertain, gap("42", "42", "queue_full")], 400)
    capped = request(f"sources/{SOURCE_ID}/coverage", token=READ_TOKEN)
    assert capped["status"] == "partial" and capped["truncated"]
    assert len(capped["gaps"]) == 32
    assert all(
        entry["report"]["reason"] == "acknowledgement_unconfirmed"
        for entry in capped["gaps"]
    )
    print(
        "Producer coverage passed: exact gaps, conflicts, uncertainty, and epoch isolation."
    )


if __name__ == "__main__":
    smoke()

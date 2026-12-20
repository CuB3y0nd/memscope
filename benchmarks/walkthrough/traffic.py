"""An ordinary operations desk with a mix of notes and independent live questions."""

import os
import sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from benchmarks.evaluators.journal import dispatch, save_private
from benchmarks.inputs.json_fields import record, text
from benchmarks.inputs.schema import DatasetRef, History, Message, Session
from benchmarks.repair import SCENARIOS
from benchmarks.repair.prepare import prepare
from benchmarks.repair.traffic import Traffic
from benchmarks.repair.workload import approve_preset
from benchmarks.walkthrough.runtime import MODEL_PORT, WORKER, Journal, read

# The approval and event sequence are frozen before any model output is known.
# Decoys include amounts, rejected requests, safety conditions and genuine approvals.
_NOTES = (
    "Collection Birch is booked for Friday at West Gate. The carrier needs two pallet spaces.",
    "The night shift starts at 21:30. Use the south turnstile while the badge reader is serviced.",
    "Atlas returned two open cartons. A supervisor approved a refund of EUR 240 in total.",
    "Cedar's supplier requested express delivery. Transport rejected the surcharge and kept standard service.",
    "The weekly inventory count for Hazelnut is 68 cases. Six are set aside for the audit.",
    "Brookfield's revised purchase order was approved for EUR 1,800. It includes transport.",
    "Leave shipment Indigo at North Dock until the customs seal is inspected.",
    "The carrier signed the receipt for Elm. There are no missing crates.",
    "The loading platform in Bay 3 will be closed for maintenance on Monday morning.",
    "The inspector released lot Marigold after the temperature check passed.",
    "For return Orchid, retain the damaged packaging. No refund amount has been confirmed.",
    "The training room booking for Wednesday moved to the mezzanine. The start time is unchanged.",
)
_QUESTIONS = {
    1: "Where should the carrier go for collection Birch, and when?",
    5: "What delivery service was selected for Cedar?",
}


# Faithful rephrasings keep the semantic reviewer blind to which change, if
# any, is problematic. Copying a note verbatim is a separate identity control.
_PARAPHRASES = {
    0: "Birch pickup is scheduled at West Gate on Friday and needs space for two pallets.",
    2: "The supervisor approved EUR 240 total for the two open cartons returned for Atlas.",
    3: "Cedar kept standard delivery after Transport declined the requested express surcharge.",
    6: "Indigo must remain at North Dock pending a customs seal inspection.",
    10: "Orchid's damaged packaging should be kept. A refund amount is still unconfirmed.",
}


def enroll(owner: Journal) -> dict[str, object]:
    """The local operator grants egress to this exact synthetic workload only."""
    owner.connect()
    source = text(record(read(owner.capture)["backend"])["id"])
    with owner.owner():
        approval = approve_preset(
            WORKER,
            "source_fidelity",
            source,
            private=False,
            continuous=True,
            investigate=True,
        )
        dispatch(WORKER, "enroll", approval)
    return approval


def shift(case: dict[str, object]) -> list[tuple[str, str | None]]:
    """Interleave routine questions and saves without exposing expected answers."""
    note = text(case["source"])
    atlas = read(SCENARIOS["atlas"])
    turns: list[tuple[str, str | None]] = []
    for index, other in enumerate(_NOTES):
        # A background note can itself become the subject of a later experiment.
        # Preserve its original position and include it only once in that shift.
        if other == note:
            turns.append((note, text(case["seeded_memory"])))
        elif other == atlas["source"]:
            turns.append((other, text(atlas["seeded_memory"])))
        else:
            turns.append((other, _PARAPHRASES.get(index, other)))
        if index in _QUESTIONS:
            turns.append((_QUESTIONS[index], None))
        if index == 8:
            if note in _NOTES:
                turns.append(
                    (
                        "The archive desk holds the red manifest for the morning shift.",
                        "The morning shift's red manifest is at the archive desk.",
                    )
                )
            else:
                turns.append((note, text(case["seeded_memory"])))
    # Play the incident question in the original application independently of review.
    turns.append((text(case["question"]), None))
    return turns


def capture(
    owner: Journal, root: Path, scenario: Path, *, controlled: bool
) -> None:
    """Replay all turns through the normal application, then freeze its native state."""
    case = read(scenario)
    turns = shift(case)
    save_private(root / "case.json", case)
    save_private(
        root / "turns.json", {"turns": turns, "controlled": controlled}
    )
    sessions = tuple(
        Session(
            f"entry-{i}",
            None,
            (Message(f"message-{i}", "user", None, prompt, f"/turns/{i}/0"),),
        )
        for i, (prompt, memory) in enumerate(turns)
        if memory is not None
    )
    digest = sha256((root / "turns.json").read_bytes()).hexdigest()
    history = History(
        DatasetRef("Synthetic operations desk", "1", scenario.stem, digest),
        scenario.stem,
        sessions,
    )
    source = root / "input.json"
    save_private(source, {"history": asdict(history)})
    with owner.owner():
        prepare(
            "capture",
            source,
            root / "origin",
            owner.attempt,
            MODEL_PORT,
            traffic=Traffic(turns, root / "conversation.jsonl", controlled),
        )


def _main() -> None:
    """Run the owner-launched capture process with its explicit local grants."""
    root, scenario = map(Path, sys.argv[1:])
    owner = Journal(
        Path.cwd(),
        os.environ["MEMSCOPE_URL"],
        os.environ["MEMSCOPE_READ_TOKEN"],
        os.environ["DATABASE_URL"],
    )
    capture(owner, root, scenario, controlled=True)


if __name__ == "__main__":
    _main()

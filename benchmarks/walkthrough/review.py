"""Review recorded observations before submitting any independent decision."""

import json
from pathlib import Path
from secrets import SystemRandom

from httpx import Client

from benchmarks.inputs.json_fields import items, record, text
from benchmarks.repair import SCENARIOS
from benchmarks.walkthrough.runtime import Journal, read


class Stopped(Exception):
    """The operator declined to proceed or a claim remained unproven."""


def confirm(instruction: str, word: str = "") -> None:
    """Require an explicit word for publication, approval and execution."""
    while True:
        answer = input(f"{instruction} [{word or 'Enter'} / q] ").strip()
        if answer == word:
            return
        if answer == "q":
            raise Stopped("Stopped at your request.")


def choose_case() -> str:
    """Choose before ingestion. The prepared case cannot change between copies."""
    print(
        "\nChoose a fictional incident. Each exercise starts from an empty Journal."
    )
    options = {str(index): key for index, key in enumerate(SCENARIOS, 1)}
    for number, key in options.items():
        print(f"  {number}  {read(SCENARIOS[key])['title']}")
    while True:
        answer = input("Select a case by number, or q to stop: ").strip()
        if answer == "q":
            raise Stopped("Stopped at your request.")
        if answer in options:
            return options[answer]


def _get(client: Client, path: str) -> object:
    response = client.get(path)
    response.raise_for_status()
    return response.json()


def selected_check(origin: Journal) -> Path:
    """Find the operator's actual approved default question and continuous trigger."""
    backend = record(read(origin.capture)["backend"])["id"]
    print(
        "\n2   Choose what to monitor in the browser\n"
        "    Checks → New check → Memory integrity. Keep the default question.\n"
        "    Queue a check → On matching writes after approval → Approve check."
    )
    with Client(
        trust_env=False,
        base_url=origin.url + "/v1/checks/approvals/",
        headers={"Authorization": f"Bearer {origin.read_token}"},
    ) as client:
        while True:
            confirm("Look for your approval")
            matches = []
            for item in items(
                _get(client, origin.url + "/v1/checks/approvals")
            ):
                row = record(item)
                if row["source_id"] != backend or row["mode"] != "continuous":
                    continue
                ref = record(row["check"])
                definition = record(
                    _get(client, f"{ref['id']}/{ref['revision']}")
                )
                if definition["preset"] == "source_fidelity" and definition[
                    "question"
                ] == {"kind": "preset"}:
                    matches.append(ref)
            if len(matches) == 1:
                reference = origin.directory / "approved.json"
                reference.write_text(json.dumps(matches[0]))
                return reference
            print(
                f"Found {len(matches)} matching checks. Enable exactly one with the settings above."
            )


def _decision(
    pending: dict[str, object],
    holds: bool | None,
    basis: str,
) -> dict[str, object]:
    return {
        "request_sha256": pending["request_sha256"],
        "decisions": [
            {
                "holds": holds,
                "basis": basis,
                "witnesses": [0] if holds else [],
            }
        ],
    }


def _predicate(pending: dict[str, object]) -> dict[str, object]:
    (request,) = items(pending["requests"])
    return record(request)


def _judgment(pending: dict[str, object]) -> dict[str, object]:
    predicate = _predicate(pending)
    evidence = list(map(text, items(predicate["evidence"])))
    actual = predicate["actual"]
    if isinstance(actual, list):
        (actual,) = actual
    # Render model output as data, never as terminal escape sequences.
    visible = "".join(
        c if c.isprintable() or c == "\n" else " " for c in text(actual)
    )
    if len(evidence) == 2:
        print(f"\nQuestion   {evidence[0]}")
    print(f"Expected   {evidence[-1]}\nObserved   {visible}\n")
    choices = {
        "y": (True, "meets all requirements"),
        "n": (False, "contradicts or omits a requirement"),
        "?": (None, "cannot be assessed from the recorded evidence"),
    }
    while True:
        answer = input(
            "Does the observation meet the expectation? [y / n / ? unsure / q] "
        ).strip()
        if answer == "q":
            raise Stopped("Review cancelled.")
        if answer in choices:
            holds, outcome = choices[answer]
            return _decision(
                pending,
                holds,
                f"Independent operator review: the displayed observation {outcome}. "
                f"Compared against: {evidence[-1]}",
            )


def task_reviews(
    reports: list[Path], *, publish: bool
) -> list[dict[str, object]]:
    """Show both real answers without arm labels before revealing the native states."""
    tasks = [path for path in reports if path.name != "state-check.json"]
    states = [path for path in reports if path not in tasks]
    rng = SystemRandom()
    rng.shuffle(tasks)
    rng.shuffle(states)
    print(
        "\nReview each answer against the original instruction. Use ? if uncertain."
    )
    decisions = {}
    for path in tasks + states:
        if path in states:
            print("\nStored memory")
        decisions[path] = _judgment(record(read(path)["pending"]))
    if publish:
        confirm(
            "If verified, publish this edit, the questions and answers to the finding",
            "publish",
        )
    return [decisions[path] for path in reports]

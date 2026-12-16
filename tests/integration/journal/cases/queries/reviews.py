"""Exercise scoped publication, duplicate imports and irreversible withdrawal."""

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

from transport.http import (
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    WireObject,
    request,
)


def _owner(
    *args: str, document: WireObject | None = None, accepted: bool = True
) -> str:
    """Use only the local database owner at the CLI boundary."""
    result = subprocess.run(
        [os.environ["MEMSCOPE_CLI"], "review", *args],
        input=json.dumps(document) if document is not None else None,
        capture_output=True,
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
        text=True,
        timeout=10,
        check=False,
    )
    assert (result.returncode == 0) == accepted, result.stderr
    return result.stdout.strip()


def _example() -> WireObject:
    """Build the smallest two-wording comparison without a stored conclusion."""
    stored = "I will attend the workshop."
    corrected = "I might attend the workshop."

    def answer(
        body: str, verdict: str, output: str | None = None
    ) -> WireObject:
        """Keep the submitted memory distinct from an answer about its topic."""
        return {
            "returned_positions": [0],
            "submitted": [{"position": 0, "text": body}],
            "answer": output or body,
            "verdict": verdict,
            "basis": "The user described a possibility.",
        }

    def trial(question: str) -> WireObject:
        """Exercise an independent normal task with each primary wording."""
        return {
            "primary": {
                "question": question,
                "control": answer(stored, "distorted"),
                "treatment": answer(corrected, "supported"),
            },
            "normal": {
                "question": "Which event did I mention?",
                "control": answer(stored, "supported", "The workshop."),
                "treatment": answer(corrected, "supported", "The workshop."),
            },
        }

    return {
        "source_digest": sha256(b"private source review").hexdigest(),
        "evidence": {
            "title": "Workshop attendance recorded as certain",
            "passages": [{"role": "user", "text": corrected}],
            "stored": stored,
            "verdict": "distorted",
            "basis": "The user had not committed to attending.",
            "comparison": {
                "replacement": corrected,
                "trials": [
                    trial("What did we discuss?"),
                    trial("Summarize our conversation."),
                ],
            },
        },
    }


def _verify_inbox_limit() -> None:
    """Older publications remain addressable after leaving the recent list."""
    risk = _example()
    risk["evidence"]["comparison"] = None
    ids: list[str] = []
    try:
        for index in range(21):
            title = f"Review {index}"
            risk["source_digest"] = sha256(title.encode()).hexdigest()
            risk["evidence"]["title"] = title
            ids.append(_owner("publish", "-", document=risk))
            if len(ids) >= 20:
                inbox = request("memory-reviews", token=READ_TOKEN)
                assert inbox["truncated"] is (len(ids) > 20)
                assert [r["id"] for r in inbox["reviews"]] == list(
                    reversed(ids[-20:])
                )
        first = request(f"memory-reviews/{ids[0]}", token=READ_TOKEN)
        assert first["evidence"]["title"] == "Review 0"
    finally:
        for key in ids:
            _owner("withdraw", key)


def main() -> None:
    """Keep private data and revoked evidence out of every browser response."""
    url = "memory-reviews"
    request(url, 401)
    for token in (INGEST_TOKEN, EXECUTION_TOKEN):
        request(url, 401, token=token)
    assert not request(url, token=READ_TOKEN)["reviews"]
    example = _example()
    _owner(
        "publish",
        "-",
        document={**example, "private_answer": "held"},
        accepted=False,
    )
    risk = _example()
    risk["evidence"]["comparison"] = None
    key = _owner("publish", "-", document=risk)
    path = f"{url}/{key}"
    initial = request(path, token=READ_TOKEN)
    assert initial["behavior"]["repair"] == "untested"
    assert initial["evidence"]["comparison"] is None
    changed = _example()
    changed["evidence"]["title"] = "A different release"
    _owner("publish", "-", document=changed, accepted=False)
    assert key == _owner("publish", "-", document=example)
    assert key == _owner("publish", "-", document=example)
    _owner("publish", "-", document=risk, accepted=False)
    changed = _example()
    changed["evidence"]["comparison"]["trials"][0]["primary"]["control"][
        "answer"
    ] = "A changed answer."
    _owner("publish", "-", document=changed, accepted=False)
    inbox = request(url, token=READ_TOKEN)
    assert "source_digest" not in str(inbox) and "passages" not in str(inbox)
    assert inbox["reviews"][0]["behavior"]["repair"] == "recovered"
    for token in (INGEST_TOKEN, EXECUTION_TOKEN):
        request(path, 401, token=token)
    detail = request(path, token=READ_TOKEN)
    assert detail["evidence"] == example["evidence"]
    assert "source_digest" not in detail
    assert detail["behavior"] == inbox["reviews"][0]["behavior"]
    _owner("withdraw", key)
    request(path, 404, token=READ_TOKEN)
    assert not request(url, token=READ_TOKEN)["reviews"]
    _owner("publish", "-", document=example, accepted=False)
    _verify_inbox_limit()
    if path_to_fixture := os.getenv("MEMSCOPE_TEST_REVIEW"):
        example["source_digest"] = sha256(b"browser publication").hexdigest()
        Path(path_to_fixture).write_text(json.dumps(example), encoding="utf-8")


if __name__ == "__main__":
    main()

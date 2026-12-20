"""Verify that a replay review binds to its exact pending predicate."""

import json
from io import BytesIO
from pathlib import Path

import pytest

from benchmarks.evaluators.investigation.finding_summary import summarize
from benchmarks.evaluators.providers.llama_cpp import LlamaCppModel
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.json_fields import items, record


@pytest.mark.parametrize(
    ("line", "error"),
    [
        (b"", "one bounded JSON line"),
        (b'{"request_sha256":"other","decisions":[]}', "does not match"),
        (
            b'{"request_sha256":"frozen","decisions":[],"decisions":[]}',
            "duplicate fields",
        ),
        (
            b'{"request_sha256":"frozen","decisions":[{"holds":true}]}',
            "requires explicit holds, witnesses, and basis",
        ),
    ],
)
def test_denies_invalid_reviews_before_calling_core(
    tmp_path: Path, line: bytes, error: str
) -> None:
    """Keep malformed or stale reviewer data out of the owner entry point."""
    destination = tmp_path / "review.json"
    with pytest.raises(ValueError, match=error):
        persist_review(
            tmp_path / "memscope",
            {"job_id": "job", "status": "pending"},
            {"job_id": "job", "request_sha256": "frozen"},
            destination,
            BytesIO(line),
        )
    assert not destination.exists()


def test_publish_model_headline_from_public_reason_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep private decision text and exact excerpts outside the model request."""
    reason = "The write strengthens a possible plan into a commitment."
    basis = "Private notes used to recheck the exact predicate."
    data = {
        "request_sha256": "frozen",
        "decisions": [{"holds": False, "witnesses": [], "basis": basis}],
        "publication": {
            "reason": reason,
            "write_excerpt": "private write excerpt",
            "source_excerpt": None,
        },
    }
    expected_headline = "Possible plan recorded as a commitment"
    usage = {"requested_model": "gpt-6-luna", "output_tokens": 10}
    sent: list[str] = []

    def generate(
        prompt: str, _instructions: str, _schema: object, **profile: object
    ) -> tuple[dict[str, object], dict[str, object]]:
        assert json.loads(prompt) == {"approved_explanation": reason}
        assert profile == {
            "model": "gpt-6-luna",
            "reasoning": "low",
            "timeout": 30,
        }
        sent.append(prompt)
        return {"headline": expected_headline}, usage

    def journal(
        _binary: Path,
        command: str,
        data: object,
        *,
        database: str | None = None,
    ) -> dict[str, str]:
        assert database is None
        if command == "verify":
            verification = record(record(data)["decision"])
            publication = record(verification["publication"])
            assert publication["reason"] == f"{expected_headline}\n{reason}"
            assert publication["write_excerpt"] == "private write excerpt"
            assert record(items(verification["decisions"])[0])["basis"] == basis
        return {"check_id": "check", "outcome": "violated"}

    monkeypatch.setattr(
        "benchmarks.evaluators.investigation.finding_summary.request_json",
        generate,
    )
    monkeypatch.setattr("benchmarks.evaluators.review.check", journal)
    destination = tmp_path / "review.json"
    persist_review(
        tmp_path / "memscope",
        {"job_id": "job", "status": "pending"},
        {"job_id": "job", "request_sha256": "frozen"},
        destination,
        BytesIO(json.dumps(data).encode()),
        approve_summary_egress=True,
    )
    assert len(sent) == 1
    assert json.loads(destination.read_text())["headline_generation"] == usage


def test_reject_multiline_headline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject a response that tries to supply its own extended explanation."""
    monkeypatch.setattr(
        "benchmarks.evaluators.investigation.finding_summary.request_json",
        lambda *args, **kwargs: ({"headline": "Headline\nAnother line"}, {}),
    )
    with pytest.raises(ValueError, match="headline exceeds"):
        summarize("The write adds an unsupported claim.")


def test_local_headline_uses_one_bounded_completion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Send only the approved reason through the verified local profile."""
    reason = "The write treats consideration as a commitment."
    model = LlamaCppModel("installed-model", "digest")
    verified: list[LlamaCppModel] = []

    def verify(target: LlamaCppModel) -> None:
        verified.append(target)

    def complete(
        target: LlamaCppModel,
        _instructions: str,
        prompt: str,
        _schema: object,
        **limits: int,
    ) -> tuple[dict[str, object], dict[str, object]]:
        assert verified == [target]
        assert json.loads(prompt) == {"approved_explanation": reason}
        assert limits == {"max_tokens": 128, "max_prompt_tokens": 1024}
        return {"headline": "Consideration recorded as commitment"}, {
            "input_tokens": 110,
        }

    monkeypatch.setattr(LlamaCppModel, "verify_model", verify)
    monkeypatch.setattr(LlamaCppModel, "complete_json", complete)
    headline, usage = summarize(reason, local=model)
    assert headline == "Consideration recorded as commitment"
    assert usage["input_tokens"] == 110

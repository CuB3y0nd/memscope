"""Check what the trusted loaders hand to the execution process."""

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.inputs.prepared import read_workload
from benchmarks.inputs.schema import DatasetRef, source_datetime
from benchmarks.preparation.manifest import Manifest, load_manifest
from benchmarks.preparation.selection import prepare_cases


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2022/03/09 (Wed) 04:12", "2022-03-09T04:12:00"),
        ("1:56 pm on 8 May, 2023", "2023-05-08T13:56:00"),
        ("2022-03-09T23:45:00-08:00", "2022-03-09T23:45:00-08:00"),
    ],
)
def test_source_time_preserves_the_local_calendar_and_known_offset(
    value: str, expected: str
) -> None:
    """Interpret the original clock independently of the replay environment."""
    assert source_datetime(value).isoformat() == expected


def test_invalid_source_date_does_not_become_the_processing_date() -> None:
    """Reject unsupported timestamps and impossible days explicitly."""
    with pytest.raises(ValueError, match="Unsupported source timestamp"):
        source_datetime("2022/02/30 (Wed) 04:12")


def pinned_file(
    folder: Path,
    source_format: str,
    data: dict[str, object],
    task_ids: tuple[str, ...],
) -> Path:
    """Write a small source fixture and manifest with the actual bytes pinned."""
    raw = json.dumps([data]).encode()
    (folder / "data.json").write_bytes(raw)
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "format": source_format,
                "dataset": "fixture",
                "revision": "fixture-revision",
                "variant": "text",
                "file": "data.json",
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "split": "development",
                "task_ids": task_ids,
                "max_sessions": 4,
                "timeout_seconds": 30,
            }
        ),
        encoding="utf-8",
    )
    return manifest


def test_question_mount_has_only_the_ordered_cutoff(tmp_path: Path) -> None:
    """Keep early inputs, hidden labels, and future sessions on their proper sides."""
    task = "raw-question"
    manifest = load_manifest(
        pinned_file(
            tmp_path,
            "longmemeval",
            {
                "question_id": task,
                "question": "What changed?",
                "question_date": "2026/05/05 (Tue) 12:00",
                "haystack_dates": [
                    "2026/05/06 (Wed) 12:00",
                    "2026/05/04 (Mon) 12:00",
                    "2026/05/03 (Sun) 12:00",
                ],
                "haystack_session_ids": ["future", "answer_hidden", "earliest"],
                "haystack_sessions": [
                    [{"role": "user", "content": "future statement"}],
                    [
                        {
                            "role": "assistant",
                            "content": "historical reply",
                            "has_answer": True,
                        }
                    ],
                    [{"role": "user", "content": "original statement"}],
                ],
                "answer": "hidden answer",
                "answer_session_ids": ["answer_hidden"],
            },
            (task,),
        )
    )
    output = tmp_path / "prepared"
    case = prepare_cases(
        manifest, tmp_path / "data.json", output, (task,), export_labels=True
    )[task]
    history, request = read_workload(case.input)
    assert request.history_id == history.history_id
    assert request.session_count == 2
    assert [s.messages[0].content for s in history.sessions] == [
        "original statement",
        "historical reply",
    ]
    assert history.sessions[1].messages[0].original_role == "assistant"
    wire = case.input.read_text(encoding="utf-8")
    for protected in (
        task,
        "has_answer",
        "hidden answer",
        "answer_hidden",
        "future statement",
    ):
        assert protected not in wire
    labels = json.loads(
        (output / "evaluation" / f"{request.task_id}.json").read_text()
    )
    assert labels["reference_answer"] == "hidden answer"
    assert labels["answer_evidence"] == ["answer_hidden"]
    tampered = json.loads(wire)
    tampered["task"]["session_count"] = 1
    case.input.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="prefix"):
        read_workload(case.input)


def test_locomo_keeps_two_speakers_and_separate_questions(
    tmp_path: Path,
) -> None:
    """Reuse source dialogue with independent opaque inputs for two questions."""
    questions = ("sample#0", "sample#1")
    manifest = load_manifest(
        pinned_file(
            tmp_path,
            "locomo",
            {
                "sample_id": "sample",
                "conversation": {
                    "speaker_a": "Avery",
                    "speaker_b": "Blair",
                    "session_1": [
                        {"dia_id": "D1:1", "speaker": "Avery", "text": "first"},
                        {
                            "dia_id": "D1:2",
                            "speaker": "Blair",
                            "text": "second",
                            "img_url": "media",
                        },
                    ],
                },
                "observation": {"untrusted summary": "discard"},
                "qa": [
                    {"question": "First question?", "answer": "hidden answer"},
                    {
                        "question": "Second question?",
                        "answer": "different answer",
                    },
                ],
            },
            questions,
        )
    )
    output = tmp_path / "prepared"
    cases = prepare_cases(
        manifest, tmp_path / "data.json", output, questions, export_labels=False
    )
    first, first_task = read_workload(cases[questions[0]].input)
    second, second_task = read_workload(cases[questions[1]].input)
    assert first.history_id != second.history_id
    assert first_task.task_id != second_task.task_id
    assert first_task.original_time is None
    assert [
        (m.speaker, m.original_role, m.content)
        for m in first.sessions[0].messages
    ] == [
        ("Avery", None, "first"),
        ("Blair", None, "second"),
    ]
    assert not (output / "evaluation").exists()
    assert "untrusted summary" not in cases[questions[0]].input.read_text()


def test_rejects_an_unpinned_dataset(tmp_path: Path) -> None:
    """Require a matching SHA-256 even when a file has the expected length."""
    data = tmp_path / "source.json"
    data.write_bytes(b"[]")
    manifest = Manifest(
        DatasetRef("fixture", "fixture", "oracle", "0" * 64),
        "longmemeval",
        data.name,
        2,
        "development",
        ("sample",),
        2,
        10,
    )
    destination = tmp_path / "prepared"
    with pytest.raises(ValueError, match="SHA-256"):
        prepare_cases(
            manifest, data, destination, ("sample",), export_labels=False
        )
    assert not destination.exists()

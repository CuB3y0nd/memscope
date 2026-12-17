"""Check trusted benchmark selection, cutoff, and label separation."""

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.application import requests
from benchmarks.inputs.prepared import read_prepared, read_workload
from benchmarks.inputs.schema import source_datetime
from benchmarks.preparation.integrity_cohort import plan
from benchmarks.preparation.manifest import Manifest, load_manifest
from benchmarks.preparation.selection import prepare_cases

HISTORY = "source-history"
TASK = f"{HISTORY}#1#0"
FILENAME = "source.jsonl"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Sep 04, 2025, 18:42:18", "2025-09-04T18:42:18"),
        ("2022-03-09T23:45:00-08:00", "2022-03-09T23:45:00-08:00"),
    ],
)
def test_source_time_preserves_the_local_calendar_and_known_offset(
    value: str, expected: str
) -> None:
    """Interpret the original clock independently of replay processing time."""
    assert source_datetime(value).isoformat() == expected


def test_invalid_source_date_does_not_become_the_processing_date() -> None:
    """Reject unsupported timestamps and impossible days explicitly."""
    with pytest.raises(ValueError, match="Unsupported source timestamp"):
        source_datetime("Feb 30, 2025, 18:42:18")


def _session(
    day: int, content: str, *, role: str = "user"
) -> dict[str, object]:
    start = f"Sep {day:02d}, 2025, 18:42:18"
    return {
        "start_time": start,
        "end_time": f"Sep {day:02d}, 2025, 21:12:18",
        "dialogue": [
            {
                "role": role,
                "content": content,
                "timestamp": start,
                "dialogue_turn": 0,
            },
            {
                "role": "assistant",
                "content": " recorded assistant reply ",
                "timestamp": start,
                "dialogue_turn": 0,
            },
        ],
        "memory_points": [
            {
                "memory_content": "private annotation",
                "is_update": "True",
                "original_memories": ["private previous annotation"],
            }
        ],
        "questions": [
            {
                "question": "What changed?",
                "answer": "private answer",
                "evidence": [{"memory_content": "private annotation"}],
            }
        ],
    }


def _source(*sessions: dict[str, object]) -> dict[str, object]:
    return {
        "uuid": HISTORY,
        "persona_info": "private persona",
        "sessions": sessions,
    }


def _pinned_fixture(
    folder: Path,
    source: tuple[dict[str, object], ...],
    *,
    task_ids: tuple[str, ...] = (TASK,),
    max_sessions: int = 2,
    source_format: str = "halumem",
    split: str = "development",
) -> Manifest:
    raw = "".join(json.dumps(row) + "\n" for row in source).encode()
    (folder / FILENAME).write_bytes(raw)
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "format": source_format,
                "dataset": "fixture",
                "revision": "fixture-revision",
                "variant": "text",
                "file": FILENAME,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "split": split,
                "task_ids": task_ids,
                "max_sessions": max_sessions,
                "timeout_seconds": 30,
            }
        ),
        encoding="utf-8",
    )
    return load_manifest(manifest)


def test_integrity_plan_keeps_every_history_and_session(tmp_path: Path) -> None:
    """Include histories without selected questions and preserve source order."""
    second = {**_source(_session(4, "another history")), "uuid": "another"}
    manifest = _pinned_fixture(
        tmp_path,
        (_source(_session(4, "text"), _session(5, "later text")), second),
        max_sessions=1,
    )
    cohort = plan(manifest, tmp_path / FILENAME, batch_size=1)
    assert cohort["session_count"] == 3
    assert cohort["history_count"] == 2
    assert cohort["batches"] == [
        [{"history_id": HISTORY, "session_count": 2}],
        [{"history_id": "another", "session_count": 1}],
    ]
    workloads = tmp_path / "workloads"
    workloads.mkdir()
    plan(manifest, tmp_path / FILENAME, batch_size=1, destination=workloads)
    (first,) = sorted((workloads / "batch-001").glob("*/input.json"))
    history, task = read_prepared(first)
    assert task is None
    assert len(history.sessions) == 2
    assert [frame["operation"] for frame in requests(first)] == [
        "ingest",
        "ingest",
    ]
    assert "private answer" not in first.read_text(encoding="utf-8")


def test_integrity_plan_freezes_one_original_history_prefix(
    tmp_path: Path,
) -> None:
    """Keep the chosen history in order without future turns or answer data."""
    selected = {
        **_source(
            _session(4, "earlier context"),
            _session(5, "selected session"),
            _session(6, "future context"),
        ),
        "uuid": "selected",
    }
    manifest = _pinned_fixture(
        tmp_path, (_source(_session(4, "unrelated context")), selected)
    )
    destination = tmp_path / "prepared"
    destination.mkdir()
    cohort = plan(
        manifest,
        tmp_path / FILENAME,
        batch_size=2,
        destination=destination,
        history_position=2,
        sessions=2,
    )
    assert (cohort["history_count"], cohort["session_count"]) == (1, 2)
    (prepared,) = destination.glob("batch-*/*/input.json")
    history, task = read_prepared(prepared)
    assert task is None
    assert [session.messages[0].content for session in history.sessions] == [
        "earlier context",
        "selected session",
    ]
    assert "private answer" not in prepared.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("position", "sessions"),
    [(None, 1), (1, None), (0, 1), (1, 0), (2, 1), (1, 2)],
)
def test_integrity_plan_rejects_an_invalid_prefix(
    tmp_path: Path, position: int | None, sessions: int | None
) -> None:
    """Reject nonexistent or incomplete selections rather than shortening them."""
    manifest = _pinned_fixture(tmp_path, (_source(_session(4, "text")),))
    with pytest.raises(ValueError, match="prefix|cutoff|position"):
        plan(
            manifest,
            tmp_path / FILENAME,
            batch_size=1,
            history_position=position,
            sessions=sessions,
        )


def test_integrity_prefix_checks_for_duplicate_original_histories(
    tmp_path: Path,
) -> None:
    """A later duplicate invalidates the original source of a selected prefix."""
    manifest = _pinned_fixture(
        tmp_path,
        (_source(_session(4, "text")), _source(_session(5, "another"))),
    )
    with pytest.raises(ValueError, match="duplicate"):
        plan(
            manifest,
            tmp_path / FILENAME,
            batch_size=1,
            history_position=1,
            sessions=1,
        )


def test_integrity_prefix_rejects_formal_manifests(tmp_path: Path) -> None:
    """Keep designated formal histories out of selected development replays."""
    manifest = _pinned_fixture(
        tmp_path, (_source(_session(4, "text")),), split="formal"
    )
    with pytest.raises(ValueError, match="development manifest"):
        plan(
            manifest,
            tmp_path / FILENAME,
            batch_size=1,
            history_position=1,
            sessions=1,
        )


def test_mount_preserves_the_whole_prefix_and_excludes_source_labels(
    tmp_path: Path,
) -> None:
    """Preserve original dialogue, historical replies, and opaque identity."""
    manifest = _pinned_fixture(
        tmp_path,
        (
            _source(
                _session(4, "original distractor"),
                _session(5, "original correction"),
                _session(6, "future statement"),
            ),
        ),
    )
    output = tmp_path / "prepared"
    case = prepare_cases(
        manifest, tmp_path / FILENAME, output, (TASK,), export_labels=True
    )[TASK]
    history, request = read_workload(case.input)
    assert request.history_id == history.history_id != HISTORY
    assert request.task_id != TASK
    assert request.question == "What changed?"
    assert request.session_count == 2
    assert request.original_time is None
    assert [s.original_time for s in history.sessions] == [
        "Sep 04, 2025, 18:42:18",
        "Sep 05, 2025, 18:42:18",
    ]
    assert [m.content for s in history.sessions for m in s.messages] == [
        "original distractor",
        " recorded assistant reply ",
        "original correction",
        " recorded assistant reply ",
    ]
    assert [m.original_role for m in history.sessions[1].messages] == [
        "user",
        "assistant",
    ]
    wire = case.input.read_text(encoding="utf-8")
    for protected in (
        HISTORY,
        "private persona",
        "private annotation",
        "private previous annotation",
        "private answer",
        "original_memories",
        "future statement",
    ):
        assert protected not in wire
    labels = json.loads(
        (output / "evaluation" / f"{request.task_id}.json").read_text()
    )
    assert labels["reference_answer"] == "private answer"
    assert labels["source_task_id"] == TASK
    assert labels["answer_evidence"] == [
        {"memory_content": "private annotation"}
    ]
    assert set(labels["memory_annotations"]) == {"sessions/0", "sessions/1"}
    assert labels["memory_annotations"]["sessions/1"][0]["is_update"] == "True"
    provenance = json.loads(case.provenance.read_text())
    assert provenance["source_history_id"] == HISTORY
    assert provenance["role_mapping"] == "original-role-v1"
    source_session = provenance["sessions"][history.sessions[0].session_id]
    assert source_session["original_end_time"] == "Sep 04, 2025, 21:12:18"
    assert (
        source_session["messages"][history.sessions[0].messages[0].message_id][
            "original_time"
        ]
        == "Sep 04, 2025, 18:42:18"
    )

    tampered = json.loads(wire)
    tampered["task"]["session_count"] = 1
    case.input.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="prefix"):
        read_workload(case.input)


def test_exporting_multiple_tasks_gives_them_distinct_identities(
    tmp_path: Path,
) -> None:
    """Prepare two cutoffs for the same source with labels disabled."""
    selection = (f"{HISTORY}#0#0", TASK)
    manifest = _pinned_fixture(
        tmp_path,
        (_source(_session(4, "first"), _session(5, "second")),),
        task_ids=selection,
    )
    output = tmp_path / "prepared"
    cases = prepare_cases(
        manifest, tmp_path / FILENAME, output, selection, export_labels=False
    )
    first, first_task = read_workload(cases[selection[0]].input)
    second, second_task = read_workload(cases[TASK].input)
    assert len(first.sessions) == 1
    assert len(second.sessions) == 2
    assert first_task.task_id != second_task.task_id
    assert first.history_id != second.history_id
    assert not (output / "evaluation").exists()


@pytest.mark.parametrize(
    ("selector", "limit", "reason"),
    [
        (f"{HISTORY}#-1#0", 2, "HaluMem history ID, session, and question"),
        (TASK, 1, "history prefix exceeds the manifest budget"),
        (f"{HISTORY}#1#1", 2, "question not found"),
        (f"{HISTORY}#2#0", 3, "question session not found"),
        ("absent#0#0", 2, "history not found"),
    ],
)
def test_rejects_an_illegal_selection(
    tmp_path: Path, selector: str, limit: int, reason: str
) -> None:
    """Require a published question and a complete prefix within the budget."""
    manifest = _pinned_fixture(
        tmp_path,
        (_source(_session(4, "first"), _session(5, "second")),),
        task_ids=(selector,),
        max_sessions=limit,
    )
    destination = tmp_path / "prepared"
    with pytest.raises(ValueError, match=reason):
        prepare_cases(
            manifest,
            tmp_path / FILENAME,
            destination,
            (selector,),
            export_labels=False,
        )
    assert not destination.exists()


@pytest.mark.parametrize(
    ("second", "third", "reason"),
    [
        (_session(3, "too early"), _session(6, "future"), "out of order"),
        (
            _session(5, "text", role="tool"),
            _session(6, "future"),
            "role or text",
        ),
        (_session(5, "second"), _session(5, "overlap"), "cutoff overlaps"),
    ],
)
def test_rejects_unrepresentable_history(
    tmp_path: Path,
    second: dict[str, object],
    third: dict[str, object],
    reason: str,
) -> None:
    """Reject data whose declared cutoff or original turns cannot be trusted."""
    manifest = _pinned_fixture(
        tmp_path, (_source(_session(4, "first"), second, third),)
    )
    with pytest.raises(ValueError, match=reason):
        prepare_cases(
            manifest,
            tmp_path / FILENAME,
            tmp_path / "prepared",
            (TASK,),
            export_labels=False,
        )


def test_rejects_duplicate_original_history_identifiers(tmp_path: Path) -> None:
    """An ambiguous source history cannot supply a stable task identity."""
    row = _source(_session(4, "first"), _session(5, "second"))
    manifest = _pinned_fixture(tmp_path, (row, row))
    with pytest.raises(ValueError, match="duplicate original history IDs"):
        prepare_cases(
            manifest,
            tmp_path / FILENAME,
            tmp_path / "prepared",
            (TASK,),
            export_labels=False,
        )


def test_rejects_an_unpinned_dataset(tmp_path: Path) -> None:
    """Require a matching digest even when the file has the expected length."""
    manifest = _pinned_fixture(tmp_path, (_source(_session(4, "first")),))
    data = tmp_path / FILENAME
    data.write_bytes(data.read_bytes().replace(b"first", b"other"))
    destination = tmp_path / "prepared"
    with pytest.raises(ValueError, match="SHA-256"):
        prepare_cases(manifest, data, destination, (TASK,), export_labels=False)
    assert not destination.exists()


def test_rejects_an_unrecognized_loader(tmp_path: Path) -> None:
    """Fail early when a manifest requests an unsupported input format."""
    with pytest.raises(ValueError, match="Unsupported benchmark format"):
        _pinned_fixture(
            tmp_path,
            (_source(_session(4, "first")),),
            source_format="unsupported",
        )

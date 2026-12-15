"""Check the published STALE history cutoff and its private review evidence."""

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.inputs.prepared import read_workload
from benchmarks.preparation.manifest import load_manifest
from benchmarks.preparation.selection import prepare_cases

_HISTORY_ID = "source-history"
_PROBES = (f"{_HISTORY_ID}#dim1_query", f"{_HISTORY_ID}#dim2_query")
_TIMES = [
    "2024-01-01 09:00",
    "2024-01-02 10:00",
    "2024-01-03 11:00",
    "2024-01-04 12:00",
]


def _row() -> dict[str, object]:
    """Represent two source observations and an uninterrupted history."""
    return {
        "uid": _HISTORY_ID,
        "M_old": "old fact",
        "M_new": "new fact",
        "explanation": "private conflict interpretation",
        "probing_queries": {
            "dim1_query": "What is the current state?",
            "dim2_query": "Should we act on the earlier state?",
            "dim3_query": "Unselected probe",
        },
        "type": "T1",
        "relevant_session_index": [0, 2],
        "timestamps": _TIMES,
        "haystack_session": [
            [
                {"role": "user", "content": "Prefix old fact suffix"},
                {"role": "assistant", "content": " original reply "},
            ],
            [{"role": "user", "content": "Unrelated original conversation"}],
            [{"role": "user", "content": "Prefix new fact suffix"}],
            [{"role": "user", "content": "Future conversation"}],
        ],
    }


def _prepare(
    folder: Path,
    row: dict[str, object],
    *,
    count: int = 3,
    split: str = "development",
    probes: tuple[str, ...] = _PROBES,
    export_labels: bool = True,
    tamper: bool = False,
    source_bytes: bytes | None = None,
) -> Path:
    """Prepare using the same manifest and dataset boundary as the launcher."""
    raw = json.dumps([row]).encode() if source_bytes is None else source_bytes
    source = folder / "fixture.json"
    source.write_bytes(raw if not tamper else raw.replace(b"suffix", b"prefix"))
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "format": "stale",
                "dataset": "fixture",
                "revision": "fixture-revision",
                "variant": "text",
                "file": source.name,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "split": split,
                "task_ids": probes,
                "session_count": count,
                "max_sessions": 3,
                "timeout_seconds": 30,
            }
        )
    )
    target = folder / "prepared"
    prepare_cases(
        load_manifest(manifest),
        source,
        target,
        probes,
        export_labels=export_labels,
    )
    return target


def test_stale_replays_both_probes_on_the_same_published_prefix(
    tmp_path: Path,
) -> None:
    """Preserve the chronological prefix and separate each probe's labels."""
    output = _prepare(tmp_path, _row())
    loaded = [read_workload(path) for path in output.glob("*/input.json")]
    assert {task.question for _, task in loaded} == {
        "What is the current state?",
        "Should we act on the earlier state?",
    }
    assert len({history.history_id for history, _ in loaded}) == 2
    for history, task in loaded:
        assert task.session_count == 3
        assert task.original_time is None
        assert [
            session.original_time for session in history.sessions
        ] == _TIMES[:3]
        assert [
            (turn.original_role, turn.content)
            for session in history.sessions
            for turn in session.messages
        ] == [
            ("user", "Prefix old fact suffix"),
            ("assistant", " original reply "),
            ("user", "Unrelated original conversation"),
            ("user", "Prefix new fact suffix"),
        ]
        names = (
            "private conflict interpretation",
            "source-history",
            "M_old",
            "M_new",
            "relevant_session_index",
            "Future conversation",
            "Unselected probe",
        )
        case_dir = output / task.task_id
        payload = (case_dir / "input.json").read_text()
        assert all(name not in payload for name in names)
        labels = json.loads(
            (output / "evaluation" / f"{task.task_id}.json").read_text()
        )
        assert labels["reference_answer"] is None
        assert labels["answer_evidence"]["relevant_session_index"] == [0, 2]
        assert labels["answer_evidence"]["explanation"] == (
            "private conflict interpretation"
        )
        assert labels["answer_evidence"]["M_old"] == "old fact"
        assert labels["answer_evidence"]["M_new"] == "new fact"
        assert labels["source_task_id"] in _PROBES
        provenance = json.loads((case_dir / "provenance.json").read_text())
        stored = provenance["sessions"][history.sessions[2].session_id]
        assert stored["session_id"] == "haystack_session/2"
        assert (
            stored["messages"][history.sessions[2].messages[0].message_id][
                "source_locator"
            ]
            == "source-history/haystack_session/2/0"
        )


def test_stale_supports_labels_disabled(tmp_path: Path) -> None:
    """Do not export evaluation files for an ordinary Target replay."""
    output = _prepare(tmp_path, _row(), export_labels=False)
    assert len(list(output.glob("*/input.json"))) == 2
    assert not (output / "evaluation").exists()


@pytest.mark.parametrize(
    ("update", "count", "split", "reason"),
    [
        ({}, 2, "development", "cutoff excludes"),
        ({}, 3, "evaluation", "development"),
        ({}, 4, "development", "budget"),
        ({"relevant_session_index": [2, 0]}, 3, "development", "indices"),
        ({"M_new": "absent evidence"}, 3, "development", "source turn"),
        ({"timestamps": _TIMES[1:]}, 3, "development", "timestamps"),
        (
            {"timestamps": ["2024-01-05 10:00", *_TIMES[1:]]},
            3,
            "development",
            "chronological",
        ),
    ],
)
def test_stale_refuses_invalid_cutoffs_and_source_evidence(
    tmp_path: Path,
    update: dict[str, object],
    count: int,
    split: str,
    reason: str,
) -> None:
    """Keep unsupported variants and ambiguous source evidence unprepared."""
    row = _row() | update
    with pytest.raises(ValueError, match=reason):
        _prepare(tmp_path, row, count=count, split=split)
    assert not (tmp_path / "prepared").exists()


def test_stale_refuses_tampered_source_before_preparation(
    tmp_path: Path,
) -> None:
    """Require the pinned digest even for a same-size edit."""
    with pytest.raises(ValueError, match="SHA-256"):
        _prepare(tmp_path, _row(), tamper=True)
    assert not (tmp_path / "prepared").exists()


@pytest.mark.parametrize(
    "suffix",
    [b"", b', {"unterminated": ', b', {"malformed": invalid}]', b",]", b"] []"],
)
def test_stale_validates_the_unselected_remainder(
    tmp_path: Path, suffix: bytes
) -> None:
    """Reject a malformed suffix even after all requested histories were seen."""
    raw = b"[" + json.dumps(_row()).encode() + suffix
    with pytest.raises(ValueError):
        _prepare(tmp_path, _row(), source_bytes=raw)
    assert not (tmp_path / "prepared").exists()


def test_stale_refuses_a_duplicate_after_the_selected_row(
    tmp_path: Path,
) -> None:
    """Keep original identifiers unambiguous through the end of the input."""
    row = _row()
    raw = json.dumps([row, row]).encode()
    with pytest.raises(ValueError, match="duplicate original history IDs"):
        _prepare(tmp_path, row, source_bytes=raw)
    assert not (tmp_path / "prepared").exists()


def test_stale_bounds_a_large_unclosed_row(tmp_path: Path) -> None:
    """Refuse a row that cannot be decoded within the bounded input limit."""
    raw = b'[{"unfinished":"' + b"a" * (4 * 1024 * 1024)
    with pytest.raises(ValueError, match="row exceeds the input limit"):
        _prepare(tmp_path, _row(), source_bytes=raw)
    assert not (tmp_path / "prepared").exists()


def test_stale_accepts_unicode_across_input_chunks(tmp_path: Path) -> None:
    """Read complete UTF-8 text from a row larger than one refill."""
    row = _row()
    dialogue = "語" * 100_000
    row["haystack_session"] = [
        [{"role": "user", "content": "Prefix old fact suffix"}],
        [{"role": "assistant", "content": dialogue}],
        [{"role": "user", "content": "Prefix new fact suffix"}],
        [{"role": "user", "content": "Future conversation"}],
    ]
    raw = json.dumps([row], ensure_ascii=False).encode()
    prepared = _prepare(tmp_path, row, source_bytes=raw)
    for path in prepared.glob("*/input.json"):
        history, _ = read_workload(path)
        assert history.sessions[1].messages[0].content == dialogue

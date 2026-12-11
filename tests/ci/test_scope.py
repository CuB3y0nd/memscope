"""Verify which CI checks the changed-file command selects."""

import subprocess
import sys
from pathlib import Path

import pytest

CLASSIFIER = Path(__file__).resolve().parents[2] / "scripts/ci/scope.py"
ALL_CHECKS = {"rust", "python", "browser"}


def git(repo: Path, *args: str) -> str:
    """Run Git in the disposable test repository."""
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def commit(repo: Path, *paths: str) -> str:
    """Add example files and return the resulting commit."""
    for path in paths:
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("fixture\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "--quiet", "--allow-empty", "-m", "fixture")
    return git(repo, "rev-parse", "HEAD")


def selected_checks(repo: Path, base: str) -> set[str]:
    """Read the enabled workflow outputs from the public command."""
    result = subprocess.run(
        [sys.executable, str(CLASSIFIER), base],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    outputs = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert outputs.keys() == ALL_CHECKS
    assert set(outputs.values()) <= {"true", "false"}
    return {check for check, enabled in outputs.items() if enabled == "true"}


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (("AGENTS.md", "docs/adr/example.md", "benchmarks/README.md"), set()),
        (("benchmarks/manifests/dev-halumem.json",), {"python"}),
        (("examples/reference-agent/uv.lock",), {"python"}),
        (("python/runner/src/memscope_runner/storage.py",), {"python"}),
        (("tests/integration/frameworks/uv.lock",), {"python"}),
        (("tests/integration/frameworks/README.md",), set()),
        (("tests/integration/backends/mem0/run.sh",), {"python"}),
        (("tests/integration/backends/mem0/README.md",), set()),
        (("web/pnpm-lock.yaml",), {"browser"}),
        (("web/src/ui/styles.css", "benchmarks/run.py"), {"browser", "python"}),
        (
            ("crates/memscope-core/src/analyst/app_server.rs",),
            {"rust", "browser"},
        ),
        (("crates/memscope-cli/src/main.rs",), {"rust", "browser"}),
        (("crates/memscope-core/migrations/example.sql",), {"rust", "browser"}),
        (("tests/integration/journal/run.sh",), {"python", "browser"}),
        (("crates/memscope-protocol/src/lib.rs",), ALL_CHECKS),
        (("tests/contracts/observations.json",), ALL_CHECKS),
        ((".github/workflows/rust.yml",), ALL_CHECKS),
        (("scripts/check",), ALL_CHECKS),
        (("future/component.toml",), ALL_CHECKS),
    ],
)
def test_selects_checks_for_changed_paths(
    tmp_path: Path, paths: tuple[str, ...], expected: set[str]
) -> None:
    """Keep shared checks and skip independent work when inputs allow it."""
    git(tmp_path, "init", "--quiet")
    base = commit(tmp_path)
    commit(tmp_path, *paths)

    assert selected_checks(tmp_path, base) == expected


def test_scans_the_whole_push(tmp_path: Path) -> None:
    """Keep checks for code changed before a later docs-only commit."""
    git(tmp_path, "init", "--quiet")
    base = commit(tmp_path)
    commit(tmp_path, "benchmarks/run.py")
    commit(tmp_path, "CONTRIBUTING.md")

    assert selected_checks(tmp_path, base) == {"python"}


def test_rename_keeps_checks_for_removed_source(tmp_path: Path) -> None:
    """Check the old path when a file moves from code into documentation."""
    git(tmp_path, "init", "--quiet")
    base = commit(tmp_path, "web/src/notes.md")
    (tmp_path / "docs").mkdir()
    git(tmp_path, "mv", "web/src/notes.md", "docs/notes.md")
    git(tmp_path, "commit", "--quiet", "-m", "move")

    assert selected_checks(tmp_path, base) == {"browser"}


@pytest.mark.parametrize("base", ["", "0" * 40, "1" * 40])
def test_missing_base_enables_every_check(tmp_path: Path, base: str) -> None:
    """Run the full suite when no comparable base commit is available."""
    git(tmp_path, "init", "--quiet")
    commit(tmp_path, "AGENTS.md")

    assert selected_checks(tmp_path, base) == ALL_CHECKS

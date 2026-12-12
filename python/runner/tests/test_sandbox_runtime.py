"""Exercise Sandbox lifetime and IO against a local runtime stand-in."""

import json
import shutil
import textwrap
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep

import pytest
from memscope_runner.sandbox import Sandbox, SandboxError
from memscope_runner.sandbox import runtime as runtime_module

_SCRIPT = "printf '42\\n'"


@pytest.fixture
def platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stand in for the guardian while exercising real pipes and process waits."""
    (tmp_path / "rootfs").mkdir()
    (tmp_path / "cgroups").mkdir()
    runsc = tmp_path / "runsc"
    runsc.touch(mode=0o700)
    guardian = tmp_path / "guardian.py"
    guardian.write_text(
        textwrap.dedent(r"""        import json
        import os
        import select
        import sys
        import time
        from pathlib import Path

        base = Path(__file__).parent
        scenario = json.loads((base / "scenario.json").read_text())
        mode, cgroup, workspace, runsc, name, deadline, worker = sys.argv[1:]
        assert mode == "supervise"
        assert "DBUS_SESSION_BUS_ADDRESS" not in os.environ
        local = Path(workspace)
        result = local / "outcome"
        with (base / "calls").open("a") as calls:
            calls.write(json.dumps(sys.argv[1:]) + "\n")
        if scenario.get("startup_failed"):
            result.write_text('{"code":"unavailable"}')
            raise SystemExit(0)
        (base / "config.json").write_bytes((local / "config.json").read_bytes())
        (local / "ready").touch()
        (base / "stdin").write_bytes(sys.stdin.buffer.read())
        if scenario.get("stall"):
            cancel = select.select([int(worker)], [], [], max(0, float(deadline) - time.monotonic()))[0]
            result.write_text(json.dumps({"code": "cancelled" if cancel else "timed_out"}))
            raise SystemExit(0)
        verdict = {"code": "cleanup_failed"} if scenario.get("retained") else {"exit_code": 7}
        result.write_text(json.dumps(verdict))
        sys.stdout.write(scenario.get("output", "42\n"))
        sys.stderr.write("diagnostic\n")
        """),
        encoding="utf-8",
    )
    monkeypatch.setattr(runtime_module, "_GUARDIAN", guardian)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "tcp:host=untrusted.invalid")
    return tmp_path


def test_missing_runtime_does_not_start_guardian(platform: Path) -> None:
    """A missing approved binary disables compute without a fallback."""
    sandbox = Sandbox(
        platform / "missing", platform / "rootfs", platform / "cgroups"
    )
    with pytest.raises(SandboxError) as failure:
        sandbox.run(_SCRIPT, 5)
    assert failure.value.code == "unavailable"
    assert not (platform / "calls").exists()


def test_startup_failure_is_not_a_bash_exit(platform: Path) -> None:
    """Clean up a failed launch while keeping host diagnostics out of results."""
    _scenario(platform, startup_failed=True)
    sandbox = _sandbox(platform)
    with pytest.raises(SandboxError) as failure:
        sandbox.run(_SCRIPT, 5)
    assert failure.value.code == "unavailable"
    assert not (platform / "stdin").exists()


def test_observes_guest_exit_and_removes_its_state(platform: Path) -> None:
    """The script crosses stdin only, under approved compute and OCI limits."""
    _scenario(platform)
    result = _sandbox(platform).run(_SCRIPT, 5)
    assert (result.exit_code, result.stdout, result.stderr) == (
        7,
        "42\n",
        "diagnostic\n",
    )
    assert (platform / "stdin").read_text(encoding="utf-8") == _SCRIPT
    calls = _calls(platform)
    assert all(_SCRIPT not in call for call in calls)
    assert Path(calls[0][1]) == platform / "cgroups"
    assert _spec(platform)["root"] == {
        "path": str(platform / "rootfs"),
        "readonly": True,
    }
    assert not Path(calls[0][2]).exists()


def test_non_cgroup_directory_never_releases_script(
    platform: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject a directory on a regular filesystem using the actual guardian."""
    fake = platform / "cgroups"
    (fake / "cgroup.subtree_control").write_text("cpu memory pids\n")
    monkeypatch.setattr(
        runtime_module,
        "_GUARDIAN",
        Path(runtime_module.__file__).with_name("_guardian.py"),
    )
    with pytest.raises(SandboxError) as failure:
        _sandbox(platform).run(_SCRIPT, 5)
    assert failure.value.code == "unavailable"
    assert not list(fake.glob("memscope-sandbox-*"))


def test_combined_output_limit_never_returns_partial_success(
    platform: Path,
) -> None:
    """Stdout and stderr share the byte budget and cleanup still runs."""
    _scenario(platform, output="a" * 8192)
    with pytest.raises(SandboxError) as failure:
        _sandbox(platform).run(_SCRIPT, 5)
    assert failure.value.code == "output_limit"


def test_timeout_terminates_the_guardian_call(platform: Path) -> None:
    """A timeout remains distinct from an actual Bash exit."""
    _scenario(platform, stall=True)
    with pytest.raises(SandboxError) as failure:
        _sandbox(platform).run(_SCRIPT, 2)
    assert failure.value.code == "timed_out"
    assert (platform / "stdin").is_file()


def test_worker_cancellation_releases_the_call_slot(platform: Path) -> None:
    """Cancel an active call and permit the next call after cleanup."""
    _scenario(platform, stall=True)
    sandbox = _sandbox(platform)
    cancelled = Event()
    errors: list[SandboxError] = []

    def call() -> None:
        """Hold a first call until cancelled by the Worker."""
        try:
            sandbox.run(_SCRIPT, 5, cancel=cancelled)
        except SandboxError as error:
            errors.append(error)

    first = Thread(target=call)
    first.start()
    try:
        ready = platform / "stdin"
        deadline = monotonic() + 2
        while not ready.exists() and monotonic() < deadline:
            sleep(0.01)
        assert ready.exists()
        with pytest.raises(SandboxError) as busy:
            sandbox.run(_SCRIPT, 5)
        assert busy.value.code == "busy"
    finally:
        cancelled.set()
        first.join(timeout=6)
    assert not first.is_alive()
    assert [error.code for error in errors] == ["cancelled"]
    _scenario(platform)
    assert sandbox.run(_SCRIPT, 5).stdout == "42\n"


def test_unconfirmed_cleanup_disables_further_execution(platform: Path) -> None:
    """Successful output cannot hide a residual instance."""
    _scenario(platform, retained=True)
    sandbox = _sandbox(platform)
    with pytest.raises(SandboxError) as failure:
        sandbox.run(_SCRIPT, 5)
    assert failure.value.code == "cleanup_failed"
    previous_calls = _calls(platform)
    workspace = Path(previous_calls[0][2])
    try:
        assert workspace.is_dir() and workspace.stat().st_mode & 0o777 == 0o700
        assert str(workspace) in str(failure.value)
        assert "memscope-sandbox-" in str(failure.value)
        with pytest.raises(SandboxError) as second:
            sandbox.run(_SCRIPT, 5)
        assert second.value.code == "cleanup_failed"
        assert _calls(platform) == previous_calls
    finally:
        shutil.rmtree(workspace)


def _sandbox(platform: Path) -> Sandbox:
    """Use the approved fixture paths through the public Sandbox interface."""
    return Sandbox(
        platform / "runsc", platform / "rootfs", platform / "cgroups"
    )


def _scenario(platform: Path, **overrides: object) -> None:
    """Set external observations returned by the runtime stand-in."""
    (platform / "scenario.json").write_text(
        json.dumps(overrides), encoding="utf-8"
    )


def _calls(platform: Path) -> list[list[str]]:
    """Read the actual invocations observed at the local process boundary."""
    return [
        json.loads(line)
        for line in (platform / "calls")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def _spec(platform: Path) -> dict[str, object]:
    """Read raw host options that reached the runtime."""
    value: dict[str, object] = json.loads(
        (platform / "config.json").read_text(encoding="utf-8")
    )
    return value

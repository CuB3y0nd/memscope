"""Exercise Sandbox lifetime and IO against a local runtime stand-in."""

import json
import socket
import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep

import pytest
from memscope_runner.sandbox import Sandbox, SandboxError
from memscope_runner.sandbox import runtime as runtime_module

_SCRIPT = "printf '42\\n'"


@pytest.fixture
def platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Provide the process, Unix-bus and cgroup boundaries without running Bash."""
    (tmp_path / "rootfs").mkdir()
    cgroups = tmp_path / "cgroups"
    cgroups.mkdir()
    monkeypatch.setattr(runtime_module, "_CGROUP_ROOT", cgroups)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "tcp:host=untrusted.invalid")
    executable = f"#!{sys.executable}\n" + textwrap.dedent("""\
        import json
        import os
        import sys
        import time
        from pathlib import Path

        caller = Path(__file__)
        base = caller.parent
        scenario = json.loads((base / "scenario.json").read_text())
        arguments = sys.argv[1:]
        assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={base / 'bus'}"
        with (base / "calls").open("a") as calls:
            calls.write(json.dumps([caller.name, *arguments]) + "\\n")
        if caller.name == "systemd-run":
            if scenario.get("startup_failed"):
                sys.stderr.write("trusted launch diagnostic\\n")
                raise SystemExit(23)
            fields = dict(arg.split("=", 1) for arg in arguments if "=" in arg)
            unit = fields["--unit"]
            group = base / "cgroups" / "app.slice" / unit
            group.mkdir(parents=True)
            (group / "cpu.max").write_text("100000 100000")
            (group / "memory.max").write_text("1073741824")
            (group / "memory.swap.max").write_text("0")
            (group / "pids.max").write_text(scenario.get("pids", "64"))
            (base / "config.json").write_bytes((Path(fields["--bundle"]) / "config.json").read_bytes())
            Path(fields["--pid-file"]).touch()
            (base / "stdin").write_bytes(sys.stdin.buffer.read())
            if scenario.get("stall"):
                time.sleep(10)
            sys.stdout.write(scenario.get("output", "42\\n"))
            sys.stderr.write("diagnostic\\n")
            raise SystemExit(7)
        if caller.name == "systemctl" and "show" in arguments:
            if "--property=ControlGroup" in arguments:
                print(f"/app.slice/{arguments[-1]}")
            else:
                print("inactive")
        if caller.name == "runsc" and "list" in arguments and scenario.get("retained"):
            print("unexpected sandbox")
        """)
    for name in ("systemd-run", "systemctl", "runsc"):
        path = tmp_path / name
        path.write_text(executable, encoding="utf-8")
        path.chmod(0o700)
    with socket.socket(socket.AF_UNIX) as bus:
        bus.bind(str(tmp_path / "bus"))
        yield tmp_path


def test_missing_runtime_does_not_create_a_service(platform: Path) -> None:
    """A missing approved binary disables compute without a fallback."""
    sandbox = Sandbox(platform / "missing", platform / "rootfs")
    with pytest.raises(SandboxError) as failure:
        sandbox.run(_SCRIPT, 5)
    assert failure.value.code == "unavailable"
    assert not (platform / "calls").exists()


def test_startup_failure_is_not_a_bash_exit(platform: Path) -> None:
    """Clean up a failed launch while keeping host diagnostics out of results."""
    _scenario(platform, startup_failed=True)
    sandbox = Sandbox(platform / "runsc", platform / "rootfs")
    with pytest.raises(SandboxError) as failure:
        sandbox.run(_SCRIPT, 5)
    assert failure.value.code == "unavailable"
    assert not (platform / "stdin").exists()
    assert _calls(platform)[-1][-2:] == ["list", "--quiet"]


def test_observes_guest_exit_and_removes_its_state(platform: Path) -> None:
    """The script crosses stdin only, under approved compute and OCI limits."""
    _scenario(platform)
    result = Sandbox(platform / "runsc", platform / "rootfs").run(_SCRIPT, 5)
    assert (result.exit_code, result.stdout, result.stderr) == (
        7,
        "42\n",
        "diagnostic\n",
    )
    assert (platform / "stdin").read_text(encoding="utf-8") == _SCRIPT
    calls = _calls(platform)
    assert all(_SCRIPT not in call for call in calls)
    assert "--network=none" in calls[0]
    assert _spec(platform)["root"] == {
        "path": str(platform / "rootfs"),
        "readonly": True,
    }
    assert calls[-4][:3] == ["systemctl", "--user", "--no-ask-password"]
    assert calls[-1][-2:] == ["list", "--quiet"]


def test_resource_mismatch_never_releases_the_script(platform: Path) -> None:
    """A service that starts without its expected controls gets no input."""
    _scenario(platform, pids="max")
    with pytest.raises(SandboxError) as failure:
        Sandbox(platform / "runsc", platform / "rootfs").run(_SCRIPT, 5)
    assert failure.value.code == "unavailable"
    received = platform / "stdin"
    assert not received.exists() or received.read_bytes() == b""
    assert _calls(platform)[-1][-2:] == ["list", "--quiet"]


def test_combined_output_limit_never_returns_partial_success(
    platform: Path,
) -> None:
    """Stdout and stderr share the byte budget and cleanup still runs."""
    _scenario(platform, output="a" * 8192)
    with pytest.raises(SandboxError) as failure:
        Sandbox(platform / "runsc", platform / "rootfs").run(_SCRIPT, 5)
    assert failure.value.code == "output_limit"
    assert _calls(platform)[-1][-2:] == ["list", "--quiet"]


def test_timeout_terminates_the_service(platform: Path) -> None:
    """A timeout remains distinct from an actual Bash exit."""
    _scenario(platform, stall=True)
    with pytest.raises(SandboxError) as failure:
        Sandbox(platform / "runsc", platform / "rootfs").run(_SCRIPT, 2)
    assert failure.value.code == "timed_out"
    assert (platform / "stdin").is_file()
    assert _calls(platform)[-1][-2:] == ["list", "--quiet"]


def test_worker_cancellation_releases_the_call_slot(platform: Path) -> None:
    """Cancel an active call and permit the next call after cleanup."""
    _scenario(platform, stall=True)
    sandbox = Sandbox(platform / "runsc", platform / "rootfs")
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
    sandbox = Sandbox(platform / "runsc", platform / "rootfs")
    with pytest.raises(SandboxError) as failure:
        sandbox.run(_SCRIPT, 5)
    assert failure.value.code == "cleanup_failed"
    previous_calls = _calls(platform)
    workspace = next(
        Path(argument.removeprefix("--bundle="))
        for argument in previous_calls[0]
        if argument.startswith("--bundle=")
    )
    assert workspace.is_dir() and workspace.stat().st_mode & 0o777 == 0o700
    assert str(workspace) in str(failure.value)
    assert "memscope-sandbox-" in str(failure.value)
    with pytest.raises(SandboxError) as second:
        sandbox.run(_SCRIPT, 5)
    assert second.value.code == "cleanup_failed"
    assert _calls(platform) == previous_calls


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

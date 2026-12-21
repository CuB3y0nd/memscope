"""Build the confined container policy for the ordinary restored application."""

from pathlib import Path

from memscope_runner.docker import PROXY_VARIABLES

GUEST_ROOT = Path(__file__).parent.resolve()
_GUEST_FILES = (
    "provider_entry.py",
    "capture_socket.py",
    "checkpoint.py",
    "responses.py",
)


def container_arguments(
    owner: str,
    vector_container: str,
    history: Path,
) -> list[str]:
    """Use the same confined guest policy for restored application controls."""
    if "," in str(GUEST_ROOT):
        raise ValueError("Invalid bind mount source")
    return [
        "create",
        "--label",
        owner,
        "--pull",
        "never",
        "--interactive",
        "--init",
        "--user",
        "65532:65532",
        "--read-only",
        "--network",
        f"container:{vector_container}",
        "--ipc",
        "none",
        "--log-driver",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--cgroupns",
        "private",
        "--cpus",
        "1",
        "--memory",
        "512m",
        "--memory-swap",
        "512m",
        "--pids-limit",
        "64",
        "--tmpfs",
        "/work:uid=65532,gid=65532,mode=0700,nosuid,nodev,noexec,size=16m",
        "--mount",
        f"type=bind,src={history},dst=/native",
        *[
            item
            for name in _GUEST_FILES
            for item in (
                "--mount",
                f"type=bind,src={GUEST_ROOT / name},"
                f"dst=/qualification/benchmarks/runner/restored/{name},readonly",
            )
        ],
        "--env",
        "PYTHONPATH=/qualification",
        "--env",
        "MEM0_DIR=/work",
        "--env",
        "TMPDIR=/work",
        "--env",
        "MEM0_TELEMETRY=false",
        *[item for name in PROXY_VARIABLES for item in ("--env", f"{name}=")],
    ]


def prepare_history(history: Path) -> None:
    """Assign only the disposable SQLite directory to the mapped guest."""
    history.chmod(0o777)
    (history / "history.sqlite").chmod(0o666)
    session = history / "sessions.sqlite"
    if session.is_file():
        session.chmod(0o666)

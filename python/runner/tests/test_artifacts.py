"""Verify immutable Runner registration through its public store interface."""

import json
import subprocess
from pathlib import Path

import pytest
from memscope_runner.artifacts import ArtifactStore, RegisteredArtifact
from memscope_runner.storage import SealedBaseline, seal_baseline

_IMAGE = "sha256:" + "a" * 64
_STARTUP = '{"profile":"reference"}'
_CONTRACT = {
    "kind": "json_lines",
    "request_id_field": "request_id",
    "max_frame_bytes": 1024,
}
_BYTE_LIMIT = 4096


def sealed_file(path: Path, value: str) -> Path:
    """Write the operator's readonly configuration or contract."""
    path.write_text(value, encoding="utf-8")
    path.chmod(0o400)
    return path


def baseline(root: Path) -> SealedBaseline:
    """Prepare an independently verified cold filesystem tree."""
    source = root / "source"
    source.mkdir()
    (source / "native.scoped").write_bytes(b"private native state")
    return seal_baseline(source, root / "baseline", byte_limit=_BYTE_LIMIT)


def image_metadata(
    monkeypatch: pytest.MonkeyPatch, *, image: str = _IMAGE
) -> None:
    """Return the same selective fields used by the normal Docker image inspect."""
    fields = [image, ["/opt/agent/run"], [], "/opt/agent"]

    def inspect(
        args: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        assert args[:3] == ["docker", "image", "inspect"]
        assert args[-1] == _IMAGE
        return subprocess.CompletedProcess(
            args, 0, "\n".join(json.dumps(value) for value in fields).encode()
        )

    monkeypatch.setattr(subprocess, "run", inspect)


def register(root: Path, monkeypatch: pytest.MonkeyPatch) -> RegisteredArtifact:
    """Register one actual set of sealed artifact files with scoped image metadata."""
    native = baseline(root)
    startup = sealed_file(root / "startup.json", _STARTUP)
    wire = sealed_file(root / "task.json", json.dumps(_CONTRACT))
    image_metadata(monkeypatch)
    return ArtifactStore(root).register(
        native,
        image_id=_IMAGE,
        startup=startup,
        task_contract=wire,
        byte_limit=_BYTE_LIMIT,
    )


def test_reopens_exact_registration_in_another_store_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the same registered identity and actual launch on an exact retry."""
    artifact = register(tmp_path, monkeypatch)
    reopened = ArtifactStore(tmp_path)
    assert reopened.open(artifact.id, byte_limit=_BYTE_LIMIT) == artifact
    assert (
        reopened.register(
            artifact.baseline,
            image_id=_IMAGE,
            startup=artifact.startup,
            task_contract=artifact.task_contract,
            byte_limit=_BYTE_LIMIT,
        )
        == artifact
    )
    assert artifact.manifest.application.entrypoint == ("/opt/agent/run",)
    assert artifact.manifest.transport.max_frame_bytes == 1024


def test_rejects_changed_bytes_or_application(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deny an older reference if the runtime or its sealed configuration differs."""
    artifact = register(tmp_path, monkeypatch)
    store = ArtifactStore(tmp_path)
    image_metadata(monkeypatch, image="sha256:" + "b" * 64)
    with pytest.raises(ValueError, match="actual application launch"):
        store.open(artifact.id, byte_limit=_BYTE_LIMIT)
    image_metadata(monkeypatch)
    artifact.startup.chmod(0o600)
    sealed_file(artifact.startup, '{"profile":"changed"}')
    with pytest.raises(
        ValueError, match="startup configuration or task contract changed"
    ):
        store.open(artifact.id, byte_limit=_BYTE_LIMIT)


def test_rejects_a_link_or_unsupported_task_wire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep local path aliases and unsupported task frames outside registration."""
    native = baseline(tmp_path)
    startup = sealed_file(tmp_path / "startup.json", _STARTUP)
    wire = sealed_file(
        tmp_path / "task.json",
        json.dumps({**_CONTRACT, "request_id_field": "id"}),
    )
    redirected = tmp_path / "redirected.json"
    redirected.symlink_to(startup)
    image_metadata(monkeypatch)
    store = ArtifactStore(tmp_path)
    with pytest.raises(ValueError, match="follows a link"):
        store.register(
            native,
            image_id=_IMAGE,
            startup=redirected,
            task_contract=wire,
            byte_limit=_BYTE_LIMIT,
        )
    with pytest.raises(ValueError, match="correlated JSON Lines"):
        store.register(
            native,
            image_id=_IMAGE,
            startup=startup,
            task_contract=wire,
            byte_limit=_BYTE_LIMIT,
        )


def test_rejects_changed_native_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A previously accepted artifact cannot reopen modified native bytes."""
    artifact = register(tmp_path, monkeypatch)
    changed = artifact.baseline.directory / "state/native.scoped"
    changed.chmod(0o600)
    sealed_file(changed, "different cold state")
    with pytest.raises(ValueError, match="manifest"):
        ArtifactStore(tmp_path).open(artifact.id, byte_limit=_BYTE_LIMIT)

"""Register cold state with its ordinary application and task transport."""

import hashlib
import json
import os
import re
import stat
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, cast

from memscope_runner.storage import SealedBaseline

_SHA256 = re.compile(r"[0-9a-f]{64}")
_MAX_DESCRIPTOR_BYTES = 256 * 1024
_MAX_TASK_FRAME_BYTES = 1024 * 1024
_IMAGE_INSPECT_DEADLINE = 10


@dataclass(frozen=True)
class ApplicationLaunch:
    """Actual image and default invocation, reported by the local runtime.

    The image identity pins the executable filesystem. The entrypoint and
    command describe the normal launch and may not be replaced at dispatch.
    Per-attempt addresses and credentials come from deployment, not a plan.
    """

    image_id: str
    entrypoint: tuple[str, ...]
    command: tuple[str, ...]
    working_directory: str


@dataclass(frozen=True)
class TaskTransport:
    """A fixed externally qualified contract for the ordinary task stream."""

    contract_sha256: str
    max_frame_bytes: int
    kind: Literal["json_lines"] = "json_lines"


@dataclass(frozen=True)
class ArtifactManifest:
    """Content identities needed to recover and launch the same application.

    Local storage addresses are separate from this manifest. A changed native
    tree, runtime, startup configuration or task contract produces a new ID.
    """

    native_manifest_sha256: str
    application: ApplicationLaunch
    startup_sha256: str
    transport: TaskTransport


@dataclass(frozen=True)
class RegisteredArtifact:
    """A verified immutable artifact and its Runner-local storage addresses."""

    id: str
    manifest: ArtifactManifest
    baseline: SealedBaseline
    startup: Path
    task_contract: Path


class ArtifactStore:
    """A trusted local store operated outside the Target's execution scope.

    Registration reuses a sealed baseline in this store and verifies the
    normal OCI entry through the local Docker Engine. A worker reopens the
    exact identity and checks the artifact again before it runs. The store
    does not accept deployment addresses or credentials from a task.
    """

    def __init__(self, root: Path) -> None:
        """Use one private canonical artifact directory provisioned by the operator."""
        self._root = root
        self._resolve(root)
        if not root.is_dir() or root.stat().st_mode & 0o022:
            raise ValueError("Expected an operator-controlled artifact store")
        records = root / "manifests"
        records.mkdir(mode=0o700, exist_ok=True)
        self._records = self._resolve(records)
        if not records.is_dir() or records.stat().st_mode & 0o022:
            raise ValueError("Expected protected artifact manifest storage")

    def register(
        self,
        baseline: SealedBaseline,
        *,
        image_id: str,
        startup: Path,
        task_contract: Path,
        byte_limit: int,
    ) -> RegisteredArtifact:
        """Create an exact durable registration or reopen an identical entry.

        Args:
            baseline: An independently prepared sealed native tree in the store.
            image_id: Exact OCI image ID as reported by the local Docker Engine.
            startup: Sealed credential-free configuration for ordinary launch.
            task_contract: Sealed contract for the existing JSON Lines entry.
            byte_limit: Verified upper bound for the complete native state.

        Raises:
            OSError: A required file or the Docker Engine was unavailable.
            ValueError: Identity, scope, bytes, or launch could not be verified.
        """
        native = self._resolve(baseline.directory)
        startup = self._resolve(startup)
        task_contract = self._resolve(task_contract)
        baseline = SealedBaseline(native, _sha(baseline.manifest_sha256))
        launch = _inspect_image(image_id)
        manifest = ArtifactManifest(
            native_manifest_sha256=baseline.manifest_sha256,
            application=launch,
            startup_sha256=_digest(_read_sealed(startup)),
            transport=_transport(_read_sealed(task_contract)),
        )
        identity = _digest(_canonical(asdict(manifest)))
        location = self._records / f"{identity}.json"
        record = {
            "manifest": asdict(manifest),
            "baseline": str(native.relative_to(self._root)),
            "startup": str(startup.relative_to(self._root)),
            "task_contract": str(task_contract.relative_to(self._root)),
        }
        payload = _canonical(record)
        if len(payload) > _MAX_DESCRIPTOR_BYTES:
            raise ValueError("The artifact registration exceeds its size limit")
        if location.exists():
            return self.open(identity, byte_limit=byte_limit)
        baseline.verify(byte_limit=byte_limit)
        if not self._install(location, payload):
            return self.open(identity, byte_limit=byte_limit)
        return RegisteredArtifact(
            identity, manifest, baseline, startup, task_contract
        )

    def open(self, identity: str, *, byte_limit: int) -> RegisteredArtifact:
        """Resolve the exact registration and reverify all bytes and launch metadata.

        Missing or changed data fails closed. The caller may not substitute an
        image tag, newer artifact, different command, or different transport.
        """
        _sha(identity)
        retained = _record(_read_sealed(self._records / f"{identity}.json"))
        if set(retained) != {
            "manifest",
            "baseline",
            "startup",
            "task_contract",
        }:
            raise ValueError("The artifact registration has an invalid shape")
        stored = _mapping(retained["manifest"])
        manifest = _manifest(stored)
        if _digest(_canonical(asdict(manifest))) != identity or _canonical(
            stored
        ) != _canonical(asdict(manifest)):
            raise ValueError(
                "The artifact manifest does not match its reference"
            )
        baseline = SealedBaseline(
            self._resolve(Path(_text(retained["baseline"]))),
            manifest.native_manifest_sha256,
        )
        startup = self._resolve(Path(_text(retained["startup"])))
        task_contract = self._resolve(Path(_text(retained["task_contract"])))
        baseline.verify(byte_limit=byte_limit)
        if (
            _digest(_read_sealed(startup)) != manifest.startup_sha256
            or _transport(_read_sealed(task_contract)) != manifest.transport
        ):
            raise ValueError(
                "The startup configuration or task contract changed"
            )
        if (
            _inspect_image(manifest.application.image_id)
            != manifest.application
        ):
            raise ValueError(
                "The installed application launch differs from approval"
            )
        return RegisteredArtifact(
            identity, manifest, baseline, startup, task_contract
        )

    def _resolve(self, path: Path) -> Path:
        """Allow only existing canonical paths inside the private store."""
        candidate = path if path.is_absolute() else self._root / path
        if (
            not self._root.is_absolute()
            or not candidate.is_relative_to(self._root)
            or candidate.resolve(strict=True) != candidate
        ):
            raise ValueError(
                "The artifact path leaves the store or follows a link"
            )
        return candidate

    @staticmethod
    def _install(location: Path, payload: bytes) -> bool:
        """Publish a readonly record atomically and never replace one."""
        with NamedTemporaryFile(
            dir=location.parent, prefix=".registration-", delete_on_close=False
        ) as staged:
            staged.write(payload)
            staged.flush()
            os.fchmod(staged.fileno(), 0o400)
            os.fsync(staged.fileno())
            try:
                os.link(staged.name, location, follow_symlinks=False)
            except FileExistsError:
                return False
            directory = os.open(location.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        return True


def _manifest(raw: dict[str, object]) -> ArtifactManifest:
    """Decode the closed current manifest and its exact application identity."""
    if set(raw) != {
        "native_manifest_sha256",
        "application",
        "startup_sha256",
        "transport",
    }:
        raise ValueError("The artifact manifest has an invalid shape")
    application = _mapping(raw["application"])
    if set(application) != {
        "image_id",
        "entrypoint",
        "command",
        "working_directory",
    }:
        raise ValueError("The application launch has an invalid shape")
    transport = _mapping(raw["transport"])
    if (
        set(transport) != {"kind", "contract_sha256", "max_frame_bytes"}
        or transport["kind"] != "json_lines"
    ):
        raise ValueError("Expected an approved JSON Lines task transport")
    return ArtifactManifest(
        native_manifest_sha256=_sha(raw["native_manifest_sha256"]),
        application=ApplicationLaunch(
            _text(application["image_id"]),
            _command(application["entrypoint"]),
            _command(application["command"]),
            _text(application["working_directory"], allow_empty=True),
        ),
        startup_sha256=_sha(raw["startup_sha256"]),
        transport=TaskTransport(
            _sha(transport["contract_sha256"]),
            _frame_limit(transport["max_frame_bytes"]),
        ),
    )


def _transport(data: bytes) -> TaskTransport:
    """Verify the existing bounded, correlated task wire declared for the image."""
    document = _record(data)
    if (
        set(document) != {"kind", "max_frame_bytes", "request_id_field"}
        or document["kind"] != "json_lines"
        or document["request_id_field"] != "request_id"
    ):
        raise ValueError(
            "Expected the supported correlated JSON Lines task contract"
        )
    return TaskTransport(
        _digest(data), _frame_limit(document["max_frame_bytes"])
    )


def _frame_limit(value: object) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 1 <= value <= _MAX_TASK_FRAME_BYTES
    ):
        raise ValueError("The task frame limit is outside the supported bound")
    return value


def _inspect_image(image: str) -> ApplicationLaunch:
    """Read only the immutable image's actual ordinary launch from Docker."""
    if not image.startswith("sha256:"):
        raise ValueError("Expected an immutable local image identity")
    _sha(image.removeprefix("sha256:"))
    try:
        completed = subprocess.run(
            [
                "docker",
                "image",
                "inspect",
                "--format",
                '{{json .Id}}{{println}}{{json (index .Config "Entrypoint")}}'
                '{{println}}{{json (index .Config "Cmd")}}'
                '{{println}}{{json (index .Config "WorkingDir")}}',
                image,
            ],
            check=True,
            capture_output=True,
            timeout=_IMAGE_INSPECT_DEADLINE,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise ValueError(
            "The approved application image is unavailable"
        ) from error
    fields = completed.stdout.splitlines()
    if len(fields) != 4 or len(completed.stdout) > _MAX_DESCRIPTOR_BYTES:
        raise ValueError(
            "The image did not report a bounded application launch"
        )
    identity, entry, command, workdir = tuple(
        json.loads(field) for field in fields
    )
    entrypoint = () if entry is None else _command(entry)
    arguments = () if command is None else _command(command)
    launch = entrypoint or arguments
    if identity != image or not launch or not launch[0]:
        raise ValueError(
            "The image does not identify its actual application launch"
        )
    directory = "" if workdir is None else _text(workdir, allow_empty=True)
    return ApplicationLaunch(image, entrypoint, arguments, directory)


def _read_sealed(path: Path) -> bytes:
    """Read one small immutable descriptor without following a final link."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        mode = os.fstat(source.fileno()).st_mode
        if not stat.S_ISREG(mode) or mode & 0o222:
            raise ValueError("Expected a sealed regular descriptor")
        data = source.read(_MAX_DESCRIPTOR_BYTES + 1)
        if not data or len(data) > _MAX_DESCRIPTOR_BYTES:
            raise ValueError("The sealed descriptor size is outside its limit")
        return data


def _record(data: bytes) -> dict[str, object]:
    """Reject duplicate keys at every level of a stored registration."""

    def object_pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("The artifact registration repeats a field")
        return result

    return _mapping(json.loads(data, object_pairs_hook=object_pairs))


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected an artifact object")
    return cast(dict[str, object], value)


def _text(value: object, *, allow_empty: bool = False) -> str:
    if (
        not isinstance(value, str)
        or (not value and not allow_empty)
        or "\x00" in value
    ):
        raise ValueError("Expected artifact text")
    return value


def _command(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > 64:
        raise ValueError("Expected a bounded application command")
    return tuple(
        _text(part, allow_empty=True) for part in cast(list[object], value)
    )


def _sha(value: object) -> str:
    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        raise ValueError("Expected a lowercase SHA-256 identity")
    return value


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()

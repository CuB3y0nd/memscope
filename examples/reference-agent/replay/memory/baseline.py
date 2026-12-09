"""Prepare and restore a quiescent native baseline for the reference Target."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Literal, TypedDict
from urllib.parse import quote

import httpx
from pydantic import TypeAdapter
from qdrant_client import QdrantClient

from replay.memory.baseline_scope import verify_visible_scope
from replay.memory.store import Memory, connect_store
from replay.profile import PROFILE

_MANIFEST = "manifest.json"
_VECTORS = "collection.snapshot"
_HISTORY = "history.sqlite"


@dataclass(frozen=True)
class WorkloadBinding:
    """Identity of the admitted history and the controls used to ingest it.

    The digest describes the exact admitted prefix, before its task runs.
    Ingestion policy names the fixed role, time, ordering, and batching rules.
    Scope is the native logical history identity. Session IDs enumerate the
    authorized prefix. The embedding source distinguishes controlled vectors
    from model-generated embeddings with the same dimension.
    """

    history_sha256: str
    ingestion_policy: str
    scope: str
    session_ids: tuple[str, ...]
    embedding_source: Literal["ollama", "fixture"]

    def __post_init__(self) -> None:
        """Reject incomplete workload bindings at the caller boundary."""
        if not re.fullmatch("[0-9a-f]{64}", self.history_sha256):
            raise ValueError(
                "Expected a SHA-256 digest of the admitted history"
            )
        if not self.ingestion_policy.strip() or not self.scope.strip():
            raise ValueError(
                "Expected a named ingestion policy and native scope"
            )
        if (
            not self.session_ids
            or any(not session.strip() for session in self.session_ids)
            or len(self.session_ids) != len(set(self.session_ids))
        ):
            raise ValueError("Expected unique admitted native session IDs")


class _FileIdentity(TypedDict):
    sha256: str
    byte_length: int


class _NativeFiles(TypedDict):
    qdrant: _FileIdentity
    sqlite: _FileIdentity


class _Manifest(TypedDict):
    schema_version: Literal[1]
    workload: WorkloadBinding
    runtime: dict[str, object]
    source_collection: str
    index: dict[str, object]
    files: _NativeFiles


_MANIFEST_SCHEMA = TypeAdapter(_Manifest)


@dataclass(frozen=True)
class BaselineArtifact:
    """Reference a sealed local artifact by its reviewed manifest digest.

    Keep the expected digest with the admission plan. The directory locates
    the bytes and supplies no authority to replace a missing or changed file.
    """

    directory: Path
    sha256: str

    def verified_manifest(self) -> _Manifest:
        """Read the bound manifest after rechecking its native file identities."""
        manifest = _read_manifest(self)
        _verify_file(self.directory / _VECTORS, manifest["files"]["qdrant"])
        _verify_file(self.directory / _HISTORY, manifest["files"]["sqlite"])
        return manifest


def _read_manifest(artifact: BaselineArtifact) -> _Manifest:
    content = (artifact.directory / _MANIFEST).read_bytes()
    if hashlib.sha256(content).hexdigest() != artifact.sha256:
        raise ValueError("Baseline manifest does not match the approved digest")
    return _MANIFEST_SCHEMA.validate_json(content, strict=True)


def _file_identity(path: Path) -> _FileIdentity:
    with path.open("rb") as source:
        return {
            "sha256": hashlib.file_digest(source, "sha256").hexdigest(),
            "byte_length": os.fstat(source.fileno()).st_size,
        }


def _verify_file(path: Path, expected: _FileIdentity) -> None:
    if _file_identity(path) != expected:
        raise ValueError(
            f"Baseline file does not match its manifest: {path.name}"
        )


def _runtime(qdrant: QdrantClient) -> dict[str, object]:
    return {
        "mem0": version("mem0ai"),
        "qdrant_client": version("qdrant-client"),
        "qdrant": qdrant.info().version,
        "sqlite": sqlite3.sqlite_version,
        "models": PROFILE,
    }


def _index(qdrant: QdrantClient, collection: str) -> dict[str, object]:
    return qdrant.get_collection(collection).config.model_dump(mode="json")


@contextmanager
def _remove_on_exit(
    remove: Callable[[], bool | None], description: str
) -> Iterator[None]:
    """Release disposable native state while preserving the original exception."""
    failure: BaseException | None = None
    try:
        yield
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            if remove() is not True:
                raise RuntimeError(f"Unconfirmed removal of {description}")
        except Exception as cleanup:
            if failure is None:
                raise
            failure.add_note(f"Failed to remove {description}: {cleanup}")


def _capture_vectors(
    qdrant: QdrantClient, http: httpx.Client, collection: str, path: Path
) -> _FileIdentity:
    snapshot = qdrant.create_snapshot(collection, wait=True)
    if snapshot is None:
        raise RuntimeError("Qdrant did not finish the requested snapshot")
    with _remove_on_exit(
        lambda: qdrant.delete_snapshot(collection, snapshot.name, wait=True),
        "temporary native snapshot",
    ):
        url = f"/collections/{collection}/snapshots/{quote(snapshot.name, safe='')}"
        with (
            http.stream("GET", url) as response,
            path.open("xb") as destination,
        ):
            response.raise_for_status()
            for chunk in response.iter_bytes():
                destination.write(chunk)
        identity = _file_identity(path)
        if identity["byte_length"] != snapshot.size or (
            snapshot.checksum is not None
            and identity["sha256"] != snapshot.checksum
        ):
            raise ValueError(
                "Downloaded Qdrant snapshot does not match native metadata"
            )
    return identity


def _check_source_configuration(store: Memory, ollama_url: str) -> None:
    """Require the reference adapter and actual model settings used at capture."""
    if type(store) is not Memory or version("mem0ai") != "2.2.1":
        raise ValueError("Baseline requires the approved Mem0 configuration")
    extraction = store.llm.config
    embedding = store.embedding_model.config
    vector = store.config.vector_store
    if (
        store.config.llm.provider != "ollama"
        or store.config.embedder.provider != "ollama"
        or vector.provider != "qdrant"
        or vector.config.embedding_model_dims
        != PROFILE["embedding"]["dimensions"]
        or store.vector_store.is_local
        or not store.vector_store.on_disk
        or type(store.db).__name__ != "SQLiteManager"
        or store.reranker is not None
        or store.custom_instructions is not None
        or extraction.model != PROFILE["extraction"]["tag"]
        or extraction.max_tokens != PROFILE["extraction"]["max_tokens"]
        or extraction.temperature != 0
        or extraction.ollama_base_url != ollama_url
        or embedding.model != PROFILE["embedding"]["tag"]
        or embedding.embedding_dims != PROFILE["embedding"]["dimensions"]
        or embedding.ollama_base_url != ollama_url
    ):
        raise ValueError("Baseline requires the approved Mem0 configuration")


def prepare_baseline(
    store: Memory,
    directory: Path,
    workload: WorkloadBinding,
    qdrant_port: int,
    *,
    ollama_url: str,
) -> BaselineArtifact:
    """Seal a Qdrant snapshot and SQLite backup as one local artifact.

    The caller keeps the isolated source quiescent across both captures and
    verifies that the complete contents fall within the admitted workload
    and scope. Verify the installed model digests separately. Both native
    stores come from the supplied Mem0 instance. Visible membership is
    checked for the pinned single-collection layout before sealing.
    The manifest is written to a new private directory after both files
    complete. On failure, discard the partial artifact and propagate the
    original error.
    """
    _check_source_configuration(store, ollama_url)
    if store.db.db_path == ":memory:":
        raise ValueError("Baseline preparation requires a native SQLite file")
    history = Path(store.db.db_path).resolve(strict=True)
    qdrant = store.vector_store.client
    base_url = f"http://127.0.0.1:{qdrant_port}"
    if qdrant.http.client.host.rstrip("/") != base_url:
        raise ValueError(
            "The Qdrant endpoint must match the supplied Mem0 store"
        )
    collection = store.vector_store.collection_name
    if qdrant.collection_exists(f"{collection}_entities"):
        raise ValueError(
            "Baseline does not yet support Mem0's auxiliary entity collection"
        )
    directory.mkdir(mode=0o700)
    try:
        with httpx.Client(
            base_url=base_url,
            timeout=30,
            trust_env=False,
        ) as http:
            vectors = _capture_vectors(
                qdrant, http, collection, directory / _VECTORS
            )
        history_path = directory / _HISTORY
        with (
            closing(
                sqlite3.connect(f"{history.as_uri()}?mode=ro", uri=True)
            ) as live,
            closing(sqlite3.connect(history_path)) as backup,
        ):
            live.backup(backup)
        verify_visible_scope(
            qdrant,
            collection,
            history_path,
            scope=workload.scope,
            session_ids=workload.session_ids,
        )
        manifest: _Manifest = {
            "schema_version": 1,
            "workload": workload,
            "runtime": _runtime(qdrant),
            "source_collection": collection,
            "index": _index(qdrant, collection),
            "files": {
                "qdrant": vectors,
                "sqlite": _file_identity(history_path),
            },
        }
        content = json.dumps(
            {**manifest, "workload": asdict(workload)},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
        ).encode()
        manifest_path = directory / _MANIFEST
        manifest_path.write_bytes(content)
        for path in (directory / _VECTORS, history_path, manifest_path):
            path.chmod(0o400)
        return BaselineArtifact(directory, hashlib.sha256(content).hexdigest())
    except BaseException as error:
        try:
            shutil.rmtree(directory)
        except OSError as cleanup:
            error.add_note(f"Failed to remove incomplete baseline: {cleanup}")
        raise


def _upload_vectors(
    http: httpx.Client,
    collection: str,
    path: Path,
    expected: _FileIdentity,
) -> None:
    with path.open("rb") as stream:
        response = http.post(
            f"/collections/{collection}/snapshots/upload",
            params={
                "wait": "true",
                "priority": "snapshot",
                "checksum": expected["sha256"],
            },
            files={"snapshot": stream},
        )
    response.raise_for_status()
    if response.json()["result"] is not True:
        raise RuntimeError("Qdrant did not apply the verified snapshot")


@contextmanager
def restore_baseline(
    artifact: BaselineArtifact,
    expected: WorkloadBinding,
    *,
    scratch: Path,
    ollama_url: str,
    qdrant_port: int,
) -> Iterator[Memory]:
    """Open one disposable writable native copy of the approved artifact.

    Compare workload and runtime identity and verify the exact staged bytes
    before restoring. The caller supplies independently approved inputs,
    checks the installed model digests, and owns the disposable storage
    instance. The restored collection must match the frozen index settings.
    Upon exit remove the native copy and its temporary files, including
    after an exception in the caller.
    """
    manifest = _read_manifest(artifact)
    if manifest["workload"] != expected:
        raise ValueError("Baseline does not match the approved workload")
    with closing(
        QdrantClient(host="127.0.0.1", port=qdrant_port, trust_env=False)
    ) as qdrant:
        if manifest["runtime"] != _runtime(qdrant):
            raise ValueError(
                "Baseline does not match the running native profile"
            )
        with tempfile.TemporaryDirectory(
            prefix="restore-", dir=scratch
        ) as working:
            directory = Path(working)
            vectors = directory / _VECTORS
            history = directory / _HISTORY
            shutil.copyfile(artifact.directory / _VECTORS, vectors)
            _verify_file(vectors, manifest["files"]["qdrant"])
            shutil.copyfile(artifact.directory / _HISTORY, history)
            _verify_file(history, manifest["files"]["sqlite"])
            collection = f"replay_{uuid.uuid4().hex}"
            entities = f"{collection}_entities"
            with (
                httpx.Client(
                    base_url=f"http://127.0.0.1:{qdrant_port}",
                    timeout=30,
                    trust_env=False,
                ) as http,
                _remove_on_exit(
                    lambda: qdrant.delete_collection(collection),
                    "restored collection",
                ),
                _remove_on_exit(
                    lambda: (
                        not qdrant.collection_exists(entities)
                        or qdrant.delete_collection(entities)
                    ),
                    "restored entity collection",
                ),
            ):
                _upload_vectors(
                    http, collection, vectors, manifest["files"]["qdrant"]
                )
                if _index(qdrant, collection) != manifest["index"]:
                    raise ValueError(
                        "Restored index does not match the baseline"
                    )
                verify_visible_scope(
                    qdrant,
                    collection,
                    history,
                    scope=expected.scope,
                    session_ids=expected.session_ids,
                )
                store = connect_store(
                    history, ollama_url, qdrant_port, collection
                )
                with closing(store.vector_store.client), closing(store):
                    yield store

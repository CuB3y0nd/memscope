"""Prepare and restore the paired snapshot used by native backend controls."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Literal, NotRequired, TypedDict
from urllib.parse import quote

import httpx
from benchmark_agent.memory.native_collections import (
    disposable_collections,
    entity_collection_name,
    remove_native_resource,
)
from benchmark_agent.memory.store import Memory, connect_store
from benchmark_agent.profile import PROFILE
from pydantic import TypeAdapter
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, Modifier, VectorParams

from benchmarks.runner.mem0.scope import verify_visible_scope

_MANIFEST = "manifest.json"
_VECTORS = "collection.snapshot"
_ENTITIES = "entities.snapshot"
_HISTORY = "history.sqlite"
SESSION_FILE = "sessions.sqlite"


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
    embedding_source: Literal["llama.cpp", "fixture"]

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
    session: NotRequired[_FileIdentity]


class _EntityIndex(TypedDict):
    snapshot: _FileIdentity
    settings: dict[str, object]
    initialized: bool


class _Manifest(TypedDict):
    schema_version: Literal[1]
    workload: WorkloadBinding
    runtime: dict[str, object]
    source_collection: str
    index: dict[str, object]
    files: _NativeFiles
    entity_index: NotRequired[_EntityIndex]


_MANIFEST_SCHEMA = TypeAdapter(_Manifest)


@dataclass(frozen=True)
class PairedSnapshot:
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
        if identity := manifest["files"].get("session"):
            _verify_file(self.directory / SESSION_FILE, identity)
        if entity_index := manifest.get("entity_index"):
            _verify_file(self.directory / _ENTITIES, entity_index["snapshot"])
        return manifest

    def session(self) -> Path | None:
        """Return the exact sealed SQLite session state, when captured."""
        identity = _read_manifest(self)["files"].get("session")
        if identity is None:
            return None
        path = self.directory / SESSION_FILE
        _verify_file(path, identity)
        return path

    def stage_sqlite(self, directory: Path) -> None:
        """Stage independent writable SQLite files in a fresh native directory."""
        files = _read_manifest(self)["files"]
        _stage_file(
            self.directory / _HISTORY, directory / _HISTORY, files["sqlite"]
        )
        if identity := files.get("session"):
            _stage_file(
                self.directory / SESSION_FILE,
                directory / SESSION_FILE,
                identity,
            )


def _backup_sqlite(source: Path, destination: Path) -> None:
    """Copy committed SQLite state without sharing a live WAL with a guest."""
    with (
        closing(
            sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)
        ) as live,
        closing(sqlite3.connect(destination)) as backup,
    ):
        live.backup(backup)


def _read_manifest(artifact: PairedSnapshot) -> _Manifest:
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


def _stage_file(
    source: Path, destination: Path, expected: _FileIdentity
) -> None:
    """Verify the copied bytes against the frozen identity before opening them."""
    with source.open("rb") as incoming, destination.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)
    _verify_file(destination, expected)


def _runtime(qdrant: QdrantClient) -> dict[str, object]:
    return {
        "mem0": version("mem0ai"),
        "qdrant_client": version("qdrant-client"),
        "qdrant": qdrant.info().version,
        "sqlite": sqlite3.sqlite_version,
        "models": PROFILE,
    }


def _index_settings(
    qdrant: QdrantClient, collection: str, *, description: str
) -> dict[str, object]:
    """Validate physical Mem0 vectors and bind settings and payload indexes.

    Mem0 reuses existing collections and does not validate their vector layout.
    Qdrant's indexed-point counts are observations rather than index settings.
    """
    info = qdrant.get_collection(collection)
    vectors = info.config.params.vectors
    sparse = info.config.params.sparse_vectors or {}
    if (
        not isinstance(vectors, VectorParams)
        or vectors.size != PROFILE["embedding"]["dimensions"]
        or vectors.distance != Distance.COSINE
        or vectors.on_disk is not True
        or set(sparse) != {"bm25"}
        or sparse["bm25"].modifier != Modifier.IDF
    ):
        raise ValueError(
            f"Baseline contains an unsupported {description} vector layout"
        )
    return {
        "config": info.config.model_dump(mode="json"),
        "payload_schema": {
            name: index.model_dump(mode="json", exclude={"points"})
            for name, index in info.payload_schema.items()
        },
    }


def _capture_vectors(
    qdrant: QdrantClient, http: httpx.Client, collection: str, path: Path
) -> _FileIdentity:
    snapshot = qdrant.create_snapshot(collection, wait=True)
    if snapshot is None:
        raise RuntimeError("Qdrant did not finish the requested snapshot")
    with remove_native_resource(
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


def _check_source_configuration(store: Memory, base_url: str) -> None:
    """Require the reference adapter and actual model settings used at capture."""
    if type(store) is not Memory or version("mem0ai") != "2.2.1":
        raise ValueError("Baseline requires the approved Mem0 configuration")
    extraction = store.llm.config
    embedding = store.embedding_model.config
    vector = store.config.vector_store
    if (
        store.config.llm.provider != "openai"
        or store.config.embedder.provider != "openai"
        or vector.provider != "qdrant"
        or vector.config.embedding_model_dims
        != PROFILE["embedding"]["dimensions"]
        or store.vector_store.is_local
        or not store.vector_store.on_disk
        or type(store.db).__name__ != "SQLiteManager"
        or store.reranker is not None
        or store.custom_instructions is not None
        or extraction.model != PROFILE["extraction"]["name"]
        or extraction.max_tokens != PROFILE["extraction"]["max_tokens"]
        or extraction.temperature != 0
        or extraction.openai_base_url != base_url
        or embedding.model != PROFILE["embedding"]["name"]
        or embedding.embedding_dims != PROFILE["embedding"]["dimensions"]
        or embedding.openai_base_url != base_url
    ):
        raise ValueError("Baseline requires the approved Mem0 configuration")


def _source_entity_index(
    store: Memory, collection: str
) -> tuple[str | None, bool]:
    """Identify the physical entity collection without initializing a lazy store."""
    qdrant = store.vector_store.client
    entities = entity_collection_name(collection)
    store_names = {item.name for item in qdrant.get_collections().collections}
    if collection not in store_names or (
        entities not in store_names and qdrant.collection_exists(entities)
    ):
        raise ValueError("Baseline requires physical Qdrant collections")
    active = store._entity_store
    if active is not None and (
        entities not in store_names
        or active.collection_name != entities
        or active.client is not qdrant
    ):
        raise ValueError("Baseline cannot verify the active Mem0 entity store")
    return (entities if entities in store_names else None, active is not None)


def capture_pair(
    store: Memory,
    directory: Path,
    workload: WorkloadBinding,
    qdrant_port: int,
    *,
    base_url: str,
    snapshot_api_key: str | None = None,
    session_db: Path | None = None,
) -> PairedSnapshot:
    """Seal the Qdrant collections and SQLite backup as one local artifact.

    The caller keeps the isolated source quiescent throughout capture and
    verifies that the complete contents fall within the admitted workload
    and scope. Verify the installed model digests separately. Check the
    visible SQLite rows and entity links against the primary memory records.
    Commit the manifest to a new private directory after all captures
    complete. On failure, discard the partial artifact and propagate the
    original error.
    """
    _check_source_configuration(store, base_url)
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
    if store.collection_name != collection:
        raise ValueError("Baseline cannot verify the Mem0 collection name")
    entities, initialized = _source_entity_index(store, collection)
    index = _index_settings(
        qdrant, collection, description="primary collection"
    )
    directory.mkdir(mode=0o700)
    try:
        history_path = directory / _HISTORY
        _backup_sqlite(history, history_path)
        verify_visible_scope(
            qdrant,
            collection,
            history_path,
            scope=workload.scope,
            session_ids=workload.session_ids,
            entity_collection=entities,
        )
        with httpx.Client(
            base_url=base_url,
            timeout=30,
            trust_env=False,
            headers={"api-key": snapshot_api_key}
            if snapshot_api_key is not None
            else None,
        ) as http:
            vectors = _capture_vectors(
                qdrant, http, collection, directory / _VECTORS
            )
            entity_index = None
            if entities is not None:
                entity_index = _EntityIndex(
                    settings=_index_settings(
                        qdrant,
                        entities,
                        description="auxiliary entity collection",
                    ),
                    snapshot=_capture_vectors(
                        qdrant, http, entities, directory / _ENTITIES
                    ),
                    initialized=initialized,
                )
        manifest: _Manifest = {
            "schema_version": 1,
            "workload": workload,
            "runtime": _runtime(qdrant),
            "source_collection": collection,
            "index": index,
            "files": {
                "qdrant": vectors,
                "sqlite": _file_identity(history_path),
            },
        }
        if session_db is not None:
            session_path = directory / SESSION_FILE
            if session_db.is_file():
                _backup_sqlite(session_db, session_path)
            else:
                # The owned application has never initialized a session at
                # this pre-task boundary.
                session_path.touch(exist_ok=False)
            manifest["files"]["session"] = _file_identity(session_path)
        if entity_index is not None:
            manifest["entity_index"] = entity_index
        content = json.dumps(
            {**manifest, "workload": asdict(workload)},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
        ).encode()
        manifest_path = directory / _MANIFEST
        manifest_path.write_bytes(content)
        for path in directory.iterdir():
            path.chmod(0o400)
        return PairedSnapshot(directory, hashlib.sha256(content).hexdigest())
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
def restore_pair(
    artifact: PairedSnapshot,
    expected: WorkloadBinding,
    *,
    scratch: Path,
    base_url: str,
    qdrant_port: int,
) -> Iterator[Memory]:
    """Open one disposable writable native copy of the approved artifact.

    Compare workload and runtime identity and verify the exact staged bytes
    before restoring. The caller supplies independently approved inputs,
    checks the installed model digests, and owns the disposable storage
    instance. Recheck the frozen index settings and entity links after
    restoring under new names. Reuse the native point IDs and preserve
    the entity client's lazy initialization state. Remove the restored
    collections and temporary files on exit, including after an upload
    failure or an exception in the caller.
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
            _stage_file(
                artifact.directory / _VECTORS,
                vectors,
                manifest["files"]["qdrant"],
            )
            _stage_file(
                artifact.directory / _HISTORY,
                history,
                manifest["files"]["sqlite"],
            )
            entity_index = manifest.get("entity_index")
            entity_snapshot = directory / _ENTITIES
            if entity_index is not None:
                _stage_file(
                    artifact.directory / _ENTITIES,
                    entity_snapshot,
                    entity_index["snapshot"],
                )
            collection = f"replay_{uuid.uuid4().hex}"
            entities = entity_collection_name(collection)
            with (
                httpx.Client(
                    base_url=f"http://127.0.0.1:{qdrant_port}",
                    timeout=30,
                    trust_env=False,
                ) as http,
                disposable_collections(qdrant, collection),
            ):
                _upload_vectors(
                    http, collection, vectors, manifest["files"]["qdrant"]
                )
                if (
                    _index_settings(
                        qdrant, collection, description="primary collection"
                    )
                    != manifest["index"]
                ):
                    raise ValueError(
                        "Restored index does not match the baseline"
                    )
                if entity_index is not None:
                    _upload_vectors(
                        http,
                        entities,
                        entity_snapshot,
                        entity_index["snapshot"],
                    )
                verify_visible_scope(
                    qdrant,
                    collection,
                    history,
                    scope=expected.scope,
                    session_ids=expected.session_ids,
                    entity_collection=entities
                    if entity_index is not None
                    else None,
                )
                store = connect_store(
                    history, base_url, qdrant_port, collection, qdrant=qdrant
                )
                with closing(store):
                    if (
                        _index_settings(
                            qdrant, collection, description="primary collection"
                        )
                        != manifest["index"]
                    ):
                        raise ValueError(
                            "Reopened index does not match the baseline"
                        )
                    if entity_index is not None and entity_index["initialized"]:
                        active = store.entity_store
                        if (
                            active.collection_name != entities
                            or active.client is not store.vector_store.client
                        ):
                            raise ValueError(
                                "Restored entity store is not bound to the copy"
                            )
                    if (
                        entity_index is not None
                        and _index_settings(
                            qdrant,
                            entities,
                            description="auxiliary entity collection",
                        )
                        != entity_index["settings"]
                    ):
                        raise ValueError(
                            "Restored entity index does not match the baseline"
                        )
                    yield store

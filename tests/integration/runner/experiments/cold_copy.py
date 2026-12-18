"""Exercise sealed cold filesystem copies with native Mem0 stores."""

import argparse
import json
import os
import secrets
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import urlopen

import jwt
from backends.mem0.suite.native.queries import search_hits
from backends.mem0.suite.observations.model import FixedEmbeddingClient
from backends.mem0.suite.snapshots.replacement import (
    Replacement,
    read_points,
    replace_content,
)
from benchmark_agent.memory.native_collections import entity_collection_name
from benchmark_agent.memory.store import Memory, connect_store
from benchmark_agent.profile import PROFILE
from benchmark_agent.protocol import MAX_FRAME_BYTES
from memscope_runner.artifacts import ArtifactStore
from memscope_runner.storage import SealedBaseline, seal_baseline

from benchmarks.inputs.json_fields import text
from runner.model import build_reference_image
from runner.restored.acceptance import (
    AttemptJournal,
    comparison_journals,
    verify_restored_capture,
)
from runner.restored.launch import qualify_protected_recall, run_restored
from runner.worker import CONTAINER_ID, OWNER_LABEL, _docker, _remove

# The locked Qdrant release used by the native backend controls.
_IMAGE = (
    "qdrant/qdrant@sha256:"
    "688a2aad51c5d5321b475f797ba54d706c712988b80a20d4a56bc70b321f3649"
)
_COLLECTION = "cold_copy_control"
_SCOPE = "cold-control"
_MESSAGE_SCOPE = f"user_id={_SCOPE}"
_HISTORY = "history"
_SQLITE = "history.sqlite"
_TEXT = "The office opens at nine."
_TURN = "Preserve this scoped history."
_BUDGET = 2 * 1024 * 1024 * 1024
_QUESTIONS = ("When does the office open?", "What are its opening hours?")
_NATIVE_TIMEOUT = 35


def _write_native_auth(scratch: Path) -> tuple[Path, str]:
    """Write a private disposable Qdrant signing configuration."""
    master = secrets.token_hex(32)
    service = scratch / "protected-qdrant.yaml"
    service.touch(mode=0o600)
    service.write_text(
        f"service:\n  api_key: {master}\n  jwt_rbac: true\n", encoding="utf-8"
    )
    return service, master


def _issue_recall_credential(scratch: Path, master: str) -> Path:
    """Issue a short-lived token for the restored collections before guest launch."""
    credential = scratch / "native-access"
    credential.touch(mode=0o600)
    credential.write_text(
        jwt.encode(
            {
                "exp": int(time.time()) + 120,
                "access": [
                    {"collection": name, "access": "rw"}
                    for name in (
                        _COLLECTION,
                        entity_collection_name(_COLLECTION),
                    )
                ],
            },
            master,
            algorithm="HS256",
        ),
        encoding="utf-8",
    )
    # Rootless Docker's guest UID needs read access to this per-copy token.
    # The 0700 scratch directory still excludes other host users.
    credential.chmod(0o444)
    return credential


@contextmanager
def _vector_store(
    state: Path,
    *,
    confined: bool = False,
    snapshot: Path | None = None,
    auth_config: Path | None = None,
) -> Iterator[tuple[str, int | None]]:
    """Start and stop one Qdrant with an independent bind-mounted tree."""
    name = f"memscope-cold-check-{uuid.uuid4().hex[:12]}"
    storage = state / "qdrant"
    storage.mkdir(exist_ok=True)
    network = (
        ["--pull", "never", "--network", "none", "--log-driver", "none"]
        if confined
        else ["--publish", "127.0.0.1::6333"]
    )
    if snapshot is not None and (
        (not confined and auth_config is None)
        or not snapshot.is_absolute()
        or "," in str(snapshot)
    ):
        raise ValueError(
            "Snapshot startup requires a confined or authenticated restore"
        )
    if auth_config is not None and (
        not auth_config.is_absolute() or "," in str(auth_config)
    ):
        raise ValueError(
            "Native authentication requires a private configuration file"
        )
    snapshot_mount = (
        [
            "--entrypoint",
            "/qdrant/qdrant",
            "--mount",
            f"type=bind,src={snapshot},dst=/approved.snapshot,readonly",
        ]
        if snapshot is not None
        else []
    )
    snapshot_args = (
        ["--snapshot", f"/approved.snapshot:{_COLLECTION}"]
        if snapshot is not None
        else []
    )
    auth_mount = (
        [
            "--mount",
            f"type=bind,src={auth_config},dst=/runner-qdrant.yaml,readonly",
            *(
                []
                if snapshot is not None
                else ["--entrypoint", "/qdrant/qdrant"]
            ),
        ]
        if auth_config is not None
        else []
    )
    auth_args = (
        ["--config-path", "/runner-qdrant.yaml"]
        if auth_config is not None
        else []
    )
    owner = f"{OWNER_LABEL}={uuid.uuid4().hex}"
    try:
        # RootlessKit can race with another loopback port allocation.
        for retry in range(3):
            created = _docker(
                [
                    "create",
                    "--label",
                    owner,
                    "--name",
                    name,
                    *network,
                    "--env",
                    "QDRANT__TELEMETRY_DISABLED=true",
                    "--env",
                    "QDRANT__STORAGE__WAL__WAL_CAPACITY_MB=1",
                    "--mount",
                    f"type=bind,source={storage},target=/qdrant/storage",
                    *snapshot_mount,
                    *auth_mount,
                    _IMAGE,
                    *snapshot_args,
                    *auth_args,
                ],
                timeout=_NATIVE_TIMEOUT,
            )
            container = created.stdout.decode().strip()
            if not CONTAINER_ID.fullmatch(container):
                raise RuntimeError(
                    "Docker did not return a Qdrant container ID"
                )
            try:
                _docker(["start", container], timeout=_NATIVE_TIMEOUT)
            except subprocess.CalledProcessError as error:
                diagnostic = error.stderr.decode(errors="replace").strip()
                if (
                    confined
                    or retry == 2
                    or "address already in use" not in diagnostic
                ):
                    raise RuntimeError(
                        f"Unable to start the disposable Qdrant instance: {diagnostic}"
                    ) from error
                _remove(owner)
            else:
                break
        try:
            if confined:
                yield container, None
                return
            port = int(
                _docker(["port", container, "6333/tcp"])
                .stdout.decode()
                .strip()
                .rsplit(":", 1)[-1]
            )
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    with urlopen(
                        f"http://127.0.0.1:{port}/readyz", timeout=0.6
                    ) as reply:
                        if reply.status == 200:
                            break
                except OSError:
                    time.sleep(0.10)
            else:
                raise RuntimeError("Qdrant did not become ready")
            yield container, port
        finally:
            # Complete writes before taking the cold cut.
            _docker(["stop", "--time", "10", container])
    finally:
        # Create or start can time out after Docker has allocated the attempt.
        _remove(owner)


@contextmanager
def _memory(state: Path) -> Iterator[Memory]:
    history = state / _HISTORY
    history.mkdir(exist_ok=True)
    with (
        _vector_store(state) as (_, port),
        closing(
            connect_store(
                history / _SQLITE,
                "http://127.0.0.1:1/v1",
                _require_port(port),
                _COLLECTION,
            )
        ) as store,
    ):
        yield store


def _require_port(port: int | None) -> int:
    if port is None:
        raise RuntimeError("The native copy control requires a loopback port")
    return port


def _recall(store: Memory) -> list[tuple[str, str]]:
    return [
        (text(hit["id"]), text(hit["memory"]))
        for hit in search_hits(store, _SCOPE, "office hours")
    ]


def _reject_changed_native_precondition(store: Memory, native_id: str) -> None:
    """Hold a real point's body fixed while changing protected native metadata."""
    approved = read_points(store, _SCOPE, with_vectors=True)
    native = store.vector_store
    native.client.set_payload(
        native.collection_name,
        payload={"concurrent_metadata": "changed"},
        points=[native_id],
        wait=True,
    )
    current = read_points(store, _SCOPE, with_vectors=True)
    assert current != approved
    before_history = store.history(native_id)
    try:
        replace_content(
            store,
            _SCOPE,
            approved,
            Replacement(native_id, _TEXT, "The office opens at seven."),
        )
    except ValueError as error:
        assert (
            str(error)
            == "The approved native point inventory changed before update"
        )
    else:
        raise AssertionError("The stale replacement was not refused")
    assert read_points(store, _SCOPE, with_vectors=True) == current
    assert store.history(native_id) == before_history
    print(
        "A stale native precondition with unchanged text was refused before update."
    )


def _register_application(
    scratch: Path, baseline: SealedBaseline, image: str
) -> str:
    """Pin the actual native baseline and ordinary Target launch before restore."""
    startup = scratch / "startup.json"
    startup.write_text(
        json.dumps(
            {"collection": _COLLECTION, "history": _HISTORY, "profile": PROFILE}
        ),
        encoding="utf-8",
    )
    contract = scratch / "task-contract.json"
    contract.write_text(
        json.dumps(
            {
                "kind": "json_lines",
                "request_id_field": "request_id",
                "max_frame_bytes": MAX_FRAME_BYTES,
            }
        ),
        encoding="utf-8",
    )
    for descriptor in (startup, contract):
        descriptor.chmod(0o400)
    registered = ArtifactStore(scratch).register(
        baseline,
        image_id=image,
        startup=startup,
        task_contract=contract,
        byte_limit=_BUDGET,
    )
    resolved = ArtifactStore(scratch).open(registered.id, byte_limit=_BUDGET)
    assert resolved == registered
    print(
        "Registered and reopened the sealed state and ordinary Target launch."
    )
    return resolved.manifest.application.image_id


def _verify_origin(
    source: Path, directory: Path, baseline: SealedBaseline
) -> None:
    """Remeasure both closed native stores against the sealed baseline."""
    final_source = seal_baseline(
        source, directory / "source-final", byte_limit=_BUDGET
    )
    assert final_source.manifest_sha256 == baseline.manifest_sha256, (
        "The original cold native state changed during the comparison"
    )
    baseline.verify(byte_limit=_BUDGET)


def _verify_revision_evidence() -> None:
    """Check both the direct and reverse paths through authorized reads."""
    from transport.http import (
        EXECUTION_SOURCE,
        READ_TOKEN,
        SOURCE_ID,
        captured_version,
        request,
    )

    feed = request("events", token=READ_TOKEN)["events"]
    write, first, second = (event["observation"] for event in reversed(feed))
    assert write["payload"]["kind"] == "mutation"
    version = captured_version(write["event_id"])
    receipt = write["payload"]["native_write"]
    for recall, expected in ((first, version), (second, None)):
        assert recall["payload"]["kind"] == "retrieval"
        (hit,) = recall["payload"]["hits"]
        assert hit["native_id"] == write["payload"]["native_id"]
        assert hit["text"] == write["payload"]["text"]
        revision = hit["native_revision"]
        assert revision["scope_lifecycle"] == receipt["scope_lifecycle"]
        assert (
            revision["native_scope"] == receipt["native_scope"] == _COLLECTION
        )
        assert (revision["position"] == receipt["position"]) == (
            expected is not None
        )
        detail = request(
            f"events/{SOURCE_ID}/{recall['event_id']}", token=READ_TOKEN
        )
        assert detail["recall_versions"] == [expected]
        run = request(
            f"runs/{EXECUTION_SOURCE}/{recall['run_id']}", token=READ_TOKEN
        )
        (context,) = run["contexts"]
        (fragment,) = context["memories"]
        assert fragment["injected"]["text"] == hit["text"]
        (origin,) = fragment["sources"]
        assert origin["event_id"] == recall["event_id"]
        assert origin["position"] == 0
        assert origin.get("version_id") == expected
    (use,) = request(f"memory-versions/{version}/uses", token=READ_TOKEN)[
        "uses"
    ]
    assert use["run_id"] == first["run_id"]


def _qualify_protected_copy(
    image: str, scratch: Path, baseline: SealedBaseline, source: Path
) -> None:
    """Check revision links through the SDK and a fresh authorized Journal."""
    from transport.http import BASE_URL, CAPTURE, READ_TOKEN

    journal = AttemptJournal(BASE_URL, READ_TOKEN, CAPTURE)
    canary = scratch / "host-file-canary"
    canary.touch()
    config, master = _write_native_auth(scratch)
    with (
        baseline.clone(scratch, byte_limit=_BUDGET) as attempt,
        _vector_store(attempt.directory, confined=True, auth_config=config) as (
            container,
            _,
        ),
        journal.guest_capture(scratch) as capture,
    ):
        qualify_protected_recall(
            image,
            container,
            attempt.directory / _HISTORY,
            _COLLECTION,
            canary,
            _issue_recall_credential(scratch, master),
            capture,
        )
    _verify_revision_evidence()
    _verify_origin(source, scratch, baseline)
    print(
        "Protected Mem0 recall reached Journal and the actual model request. "
        "The metadata-only edit broke the version link, retained the recall "
        "slot, and left the original baseline intact."
    )


def main() -> None:
    """Restore the same cold Mem0 state twice and compare independent writes."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--application", action="store_true")
    mode.add_argument("--protected-recall", action="store_true")
    mode.add_argument("--live-answer", type=int, metavar="LLAMA_PORT")
    args = parser.parse_args()
    build = Path(
        os.environ.get("MEMSCOPE_CHECK_TARGET_DIR", "target")
    ).resolve()
    build.mkdir(exist_ok=True)
    with (
        TemporaryDirectory(prefix="memscope-cold-check-", dir=build) as volume,
        TemporaryDirectory(prefix="memscope-cold-check-") as second_volume,
        patch("mem0.embeddings.openai.OpenAI", FixedEmbeddingClient),
    ):
        scratch = Path(volume)
        image = (
            build_reference_image(scratch)
            if args.application
            or args.protected_recall
            or args.live_answer is not None
            else None
        )
        source = scratch / "source"
        source.mkdir()
        with _memory(source) as store:
            store.add(
                _TEXT,
                user_id=_SCOPE,
                metadata={"history_id": _SCOPE},
                infer=False,
            )
            store.db.save_messages(
                [{"role": "user", "content": _TURN}], _MESSAGE_SCOPE
            )
            (original,) = _recall(store)
            assert original[1] == _TEXT
        baseline = seal_baseline(
            source, scratch / "baseline", byte_limit=_BUDGET
        )
        if image is not None:
            image = _register_application(scratch, baseline, image)
        if args.protected_recall and image is not None:
            _qualify_protected_copy(image, scratch, baseline, source)
            return
        with (
            baseline.clone(scratch, byte_limit=_BUDGET) as first,
            baseline.clone(Path(second_volume), byte_limit=_BUDGET) as second,
        ):
            if args.live_answer is not None and image is not None:
                canary = scratch / "host-file-canary"
                canary.touch()
                captured = []
                for attempt, journal in zip(
                    (first, second), comparison_journals(), strict=True
                ):
                    with _vector_store(attempt.directory, confined=True) as (
                        container,
                        _,
                    ):
                        captured.append(
                            verify_restored_capture(
                                image,
                                container,
                                attempt.directory / _HISTORY,
                                _COLLECTION,
                                _SCOPE,
                                _QUESTIONS[0],
                                original,
                                canary,
                                args.live_answer,
                                journal,
                            )
                        )
                (left,), (right,) = captured
                assert left.request_id != right.request_id
                assert left.run_id != right.run_id
                assert left.producer_ids.isdisjoint(right.producer_ids)
                assert left.model_request == right.model_request
                print(
                    "Two independent restores submitted the same model input "
                    "from the sealed baseline. The attempt Journals rejected "
                    "each other's read and ingest grants."
                )
            elif image is not None:
                canary = scratch / "host-file-canary"
                canary.touch()
                for restore, questions in (
                    (first, _QUESTIONS[:1]),
                    (second, _QUESTIONS),
                ):
                    with _vector_store(restore.directory, confined=True) as (
                        container,
                        _,
                    ):
                        observed = run_restored(
                            image,
                            container,
                            restore.directory / _HISTORY,
                            _COLLECTION,
                            _SCOPE,
                            questions,
                            canary,
                        )
                        assert tuple(
                            reply.result for reply in observed.results
                        ) == tuple(
                            {
                                "answer": f"{question}\nObserved restored memory: {_TEXT}"
                            }
                            for question in questions
                        )
                print(
                    "Ordinary Target qualified on two independent copies "
                    f"({first.mode}, {second.mode}). "
                    "One and two ordered task responses matched the actual "
                    "memory delivered to the controlled provider."
                )
            arms = (
                (first, "The office opens at ten."),
                (second, "The office opens at eight."),
            )
            for attempt, replacement in arms:
                with _memory(attempt.directory) as store:
                    assert _recall(store) == [original]
                    assert [
                        message["content"]
                        for message in store.db.get_last_messages(
                            _MESSAGE_SCOPE
                        )
                    ] == [_TURN]
                    if attempt is first:
                        _reject_changed_native_precondition(store, original[0])
                    store.update(original[0], text=replacement)
                    assert _recall(store) == [(original[0], replacement)]
            for attempt, replacement in arms:
                with _memory(attempt.directory) as store:
                    assert _recall(store) == [(original[0], replacement)]
            modes = f"{first.mode}, {second.mode}"
        _verify_origin(source, scratch, baseline)
    print(
        f"Verified cold Mem0 restoration, independent writes ({modes}), "
        "and unchanged source and baseline manifests."
    )


if __name__ == "__main__":
    main()

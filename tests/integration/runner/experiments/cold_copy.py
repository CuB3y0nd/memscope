"""Exercise sealed cold filesystem copies with native Mem0 stores."""

import argparse
import json
import os
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backends.mem0.suite.native.queries import search_hits
from backends.mem0.suite.observations.model import FixedEmbeddingClient
from benchmark_agent.memory.store import Memory, connect_store
from benchmark_agent.profile import PROFILE
from benchmark_agent.protocol import MAX_FRAME_BYTES
from memscope_runner.artifacts import ArtifactStore
from memscope_runner.fields import text
from memscope_runner.repair import stopped_target
from memscope_runner.storage import SealedBaseline, cold_manifest, seal_baseline

from benchmarks.repair.staging import (
    promotion_state,
    qualify_target_promotion,
    staged_target_state,
)
from benchmarks.runner.image import build_agent_image
from benchmarks.runner.journal import AttemptJournal, comparison_journals
from benchmarks.runner.mem0.qdrant import (
    COLLECTION,
    COPY_BUDGET,
    issue_recall_credential,
    require_port,
    vector_store,
    write_native_auth,
)
from benchmarks.runner.mem0.replacement import (
    Replacement,
    bodies,
    read_points,
    replace_content,
    replace_on_copy,
)
from benchmarks.runner.restored.launch import (
    probe_frames,
    run_restored,
)
from benchmarks.runner.restored.verification import (
    verify_restored_capture,
)
from runner.experiments.qualify import qualify_protected_recall

_SCOPE = "cold-control"
_MESSAGE_SCOPE = f"user_id={_SCOPE}"
_HISTORY = "history"
_SQLITE = "history.sqlite"
_TEXT = "The office opens at nine."
_TURN = "Preserve this scoped history."

_QUESTIONS = ("When does the office open?", "What are its opening hours?")


class _DifferentEmbedding(FixedEmbeddingClient):
    """Use stable text-dependent vectors without contacting a model provider."""

    def vector(self, text: str, dimensions: int) -> list[float]:
        """Assign an independently verifiable dense coordinate per text."""
        coordinate = (
            int.from_bytes(sha256(text.encode()).digest()[:4]) % dimensions
        )
        return [float(i == coordinate) for i in range(dimensions)]


def qualify_multi_record_promotion(scratch: Path) -> None:
    """Exercise the staged repair against actual Qdrant and SQLite state."""
    target = scratch / "atomic-target"
    target.mkdir(mode=0o700)
    originals = (
        "Incorrect delivery window until March.",
        "Incorrect repeated delivery claim only until March.",
        "Dock 14 remains unchanged.",
    )
    corrected = (
        "Delivery begins in April.",
        "Only orders assigned in April are admitted.",
    )
    with (
        stopped_target(target),
        patch("mem0.embeddings.openai.OpenAI", _DifferentEmbedding),
    ):
        qualify_target_promotion(target)
        active = target / "state"
        active.mkdir()
        with _memory(active) as store:
            for body in originals:
                store.add(
                    body,
                    user_id=_SCOPE,
                    metadata={"history_id": _SCOPE},
                    infer=False,
                )
            before = read_points(store, _SCOPE, with_vectors=True)
            ids = {body: key for key, body in bodies(before).items()}
            assert set(ids) == set(originals)
            history = {key: store.history(key) for key in ids.values()}
        manifest = cold_manifest(active, byte_limit=COPY_BUDGET)
        digest = sha256(manifest).hexdigest()
        first = Replacement(ids[originals[0]], originals[0], corrected[0])
        second = Replacement(ids[originals[1]], originals[1], corrected[1])
        with staged_target_state(
            target, expected_manifest_sha256=digest
        ) as stage:
            with _memory(stage.path) as store:
                current = read_points(store, _SCOPE, with_vectors=True)
                assert current == before
                try:
                    replace_on_copy(
                        store,
                        _SCOPE,
                        current,
                        (
                            first,
                            Replacement(
                                second.native_id, "stale", second.content
                            ),
                        ),
                    )
                except ValueError as error:
                    assert "previous content" in str(error)
                else:
                    raise AssertionError(
                        "The native copy accepted a stale second edit"
                    )
                assert read_points(store, _SCOPE, with_vectors=True) == before
                after = replace_on_copy(store, _SCOPE, current, (first, second))
            assert cold_manifest(active, byte_limit=COPY_BUDGET) == manifest
            committed = stage.promote(before_promote=lambda: None)
        assert promotion_state(target) == "promoted"
        assert cold_manifest(active, byte_limit=COPY_BUDGET) == committed
        assert (
            cold_manifest(target / "promotion/state", byte_limit=COPY_BUDGET)
            == manifest
        )
        sealed = seal_baseline(
            active, scratch / "promoted", byte_limit=COPY_BUDGET
        )
        with (
            sealed.clone(scratch, byte_limit=COPY_BUDGET) as fresh,
            _memory(fresh.directory) as store,
        ):
            assert read_points(store, _SCOPE, with_vectors=True) == after
            for edit in (first, second):
                old_ids = {row["id"] for row in history[edit.native_id]}
                updates = [
                    row
                    for row in store.history(edit.native_id)
                    if row["id"] not in old_ids
                ]
                (update,) = updates
                assert (
                    update["event"],
                    update["old_memory"],
                    update["new_memory"],
                ) == (
                    "UPDATE",
                    edit.previous,
                    edit.content,
                )
            untouched = ids[originals[2]]
            assert before[untouched] == after[untouched]
            assert store.history(untouched) == history[untouched]
        assert promotion_state(target) == "promoted"
    print(
        "Stale group rejected before writing. Qdrant and SQLite reopened "
        "with both exact updates, the unrelated record intact, and the "
        "original generation preserved."
    )


@contextmanager
def _memory(state: Path) -> Iterator[Memory]:
    history = state / _HISTORY
    history.mkdir(exist_ok=True)
    with (
        vector_store(state) as (_, port),
        closing(
            connect_store(
                history / _SQLITE,
                "http://127.0.0.1:1/v1",
                require_port(port),
                COLLECTION,
            )
        ) as store,
    ):
        yield store


def _recall(store: Memory) -> list[tuple[str, str]]:
    return [
        (text(hit["id"]), text(hit["memory"]))
        for hit in search_hits(store, _SCOPE, "office hours")
    ]


def _verify_peer_denials(journal: AttemptJournal, peer: AttemptJournal) -> None:
    """Prove either peer's read and ingest grants are rejected."""
    from transport.http import request

    request("events", 401, origin=journal.origin, token=peer.read_token)
    for role in ("backend", "execution"):
        request(
            "events",
            401,
            origin=journal.origin,
            token=peer.capture[role]["ingest_token"],
            events=[],
        )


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
            {"collection": COLLECTION, "history": _HISTORY, "profile": PROFILE}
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
        byte_limit=COPY_BUDGET,
    )
    resolved = ArtifactStore(scratch).open(
        registered.id, byte_limit=COPY_BUDGET
    )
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
        source, directory / "source-final", byte_limit=COPY_BUDGET
    )
    assert final_source.manifest_sha256 == baseline.manifest_sha256, (
        "The original cold native state changed during the comparison"
    )
    baseline.verify(byte_limit=COPY_BUDGET)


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
        assert revision["native_scope"] == receipt["native_scope"] == COLLECTION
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
    journal = AttemptJournal.from_environment()
    canary = scratch / "host-file-canary"
    canary.touch()
    config, master = write_native_auth(scratch)
    with (
        baseline.clone(scratch, byte_limit=COPY_BUDGET) as attempt,
        vector_store(attempt.directory, confined=True, auth_config=config) as (
            container,
            _,
        ),
        journal.guest_capture(scratch) as capture,
    ):
        qualify_protected_recall(
            image,
            container,
            attempt.directory / _HISTORY,
            COLLECTION,
            canary,
            issue_recall_credential(scratch, master),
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
            build_agent_image(scratch)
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
            source, scratch / "baseline", byte_limit=COPY_BUDGET
        )
        if image is not None:
            image = _register_application(scratch, baseline, image)
        if args.protected_recall and image is not None:
            _qualify_protected_copy(image, scratch, baseline, source)
            return
        with (
            baseline.clone(scratch, byte_limit=COPY_BUDGET) as first,
            baseline.clone(
                Path(second_volume), byte_limit=COPY_BUDGET
            ) as second,
        ):
            if args.live_answer is not None and image is not None:
                canary = scratch / "host-file-canary"
                canary.touch()
                captured = []
                journals = comparison_journals()
                _verify_peer_denials(journals[0], journals[1])
                _verify_peer_denials(journals[1], journals[0])
                for attempt, journal in zip(
                    (first, second), journals, strict=True
                ):
                    (frame,) = probe_frames(_SCOPE, _QUESTIONS[0])
                    frame.update(
                        reference_date="2025-04-20",
                        recall={"top_k": 1, "limit": 1, "bytes": 1024},
                    )
                    with vector_store(attempt.directory, confined=True) as (
                        container,
                        _,
                    ):
                        captured.append(
                            verify_restored_capture(
                                image,
                                container,
                                attempt.directory / _HISTORY,
                                COLLECTION,
                                _SCOPE,
                                (frame,),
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
                    with vector_store(restore.directory, confined=True) as (
                        container,
                        _,
                    ):
                        observed = run_restored(
                            image,
                            container,
                            restore.directory / _HISTORY,
                            COLLECTION,
                            _SCOPE,
                            probe_frames(_SCOPE, *questions),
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
        if args.application:
            qualify_multi_record_promotion(scratch)
    print(
        f"Verified cold Mem0 restoration, independent writes ({modes}), "
        "and unchanged source and baseline manifests."
    )


if __name__ == "__main__":
    main()

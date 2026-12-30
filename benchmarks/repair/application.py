"""Promote a verified native change set on one stopped owner-only demo."""

import argparse
import json
import os
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from benchmark_agent.memory.store import Memory, connect_store
from benchmark_agent.model.inventory import verify_models
from memscope import MemScope
from memscope_runner.docker import IMAGE_ID, docker
from memscope_runner.fields import record, text
from memscope_runner.repair import (
    ApprovedEdit,
    ApprovedRepair,
    RepairOwner,
    stopped_target,
)
from memscope_runner.storage import cold_manifest
from memscope_runner.worker import save_private
from qdrant_client import QdrantClient

from benchmarks.repair.comparison.enrollment import Arm, Enrollment
from benchmarks.repair.comparison.evidence import confirmed_replacements
from benchmarks.repair.comparison.execution import AppliedTarget
from benchmarks.repair.comparison.plan import (
    checkpoint,
    frozen_comparison,
    write_recovery_inputs,
)
from benchmarks.repair.staging import (
    promotion_state,
    qualify_target_promotion,
    staged_target_state,
)
from benchmarks.repair.usage import record_usage
from benchmarks.repair.workload import qualifies_repair
from benchmarks.runner.deployment import MODEL_PORT
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.comparison import Comparison
from benchmarks.runner.mem0.paired import PairedSnapshot
from benchmarks.runner.mem0.qdrant import (
    COLLECTION,
    COPY_BUDGET,
    require_port,
    vector_store,
    write_native_auth,
)
from benchmarks.runner.mem0.replacement import (
    points_digest,
    read_points,
    replace_on_copy,
)


@contextmanager
def _stores(
    state: Path,
    port: int,
    snapshot: Path | None = None,
) -> Iterator[Memory]:
    """Require a fresh owner credential for every isolated native startup."""
    with TemporaryDirectory(prefix="target-access-") as private:
        config, secret = write_native_auth(Path(private))
        with (
            vector_store(state, snapshot=snapshot, auth_config=config) as (
                _,
                exposed,
            ),
            closing(
                QdrantClient(
                    host="127.0.0.1",
                    port=require_port(exposed),
                    https=False,
                    api_key=secret,
                    trust_env=False,
                )
            ) as client,
            closing(
                connect_store(
                    state / "native" / "history.sqlite",
                    f"http://127.0.0.1:{port}/v1",
                    require_port(exposed),
                    COLLECTION,
                    qdrant=client,
                )
            ) as store,
        ):
            yield store


def _precondition(
    plan: dict[str, object], target_id: UUID, image: str
) -> tuple[ApprovedRepair, Comparison]:
    """Resolve the exact owner-frozen comparison, including the physical cut."""
    frozen, comparison = frozen_comparison(Path(text(plan["comparison_file"])))
    inventory = record(frozen["inventory"])
    artifact = checkpoint(plan, "control")
    if (
        comparison.baseline != artifact
        or inventory["workload_sha256"] != plan["workload_sha256"]
    ):
        raise ValueError("The approved workload and baseline differ")
    return ApprovedRepair(
        target_id,
        artifact.sha256,
        comparison.digest,
        image,
        COLLECTION,
        tuple(
            ApprovedEdit(edit.native_id, edit.previous, edit.content)
            for edit in comparison.replacements
        ),
        text(inventory["points_sha256"]),
    ), comparison


def _history(artifact: PairedSnapshot) -> str:
    manifest = artifact.verified_manifest()
    if (
        manifest.get("entity_index") is not None
        or manifest["workload"].embedding_source != "llama.cpp"
    ):
        raise ValueError(
            "The repair requires the qualified dense-only model profile"
        )
    return manifest["workload"].scope


def prepare_target(
    directory: Path,
    plan: dict[str, object],
    image: str,
    label: str,
    port: int,
) -> dict[str, object]:
    """Provision and stop a new independent target from the sealed control.

    The owner registers the returned target and separately authorizes any
    edit. This operation invokes neither approval nor a memory update.
    """
    target_id = uuid4()
    change, comparison = _precondition(plan, target_id, image)
    artifact = comparison.baseline
    scope = _history(artifact)
    directory.mkdir(mode=0o700)
    with stopped_target(directory) as instance:
        qualify_target_promotion(directory)
        state = directory / "state"
        native = state / "native"
        native.mkdir(parents=True, mode=0o700)
        artifact.stage_sqlite(native)
        with _stores(
            state, port, artifact.directory / "collection.snapshot"
        ) as store:
            before = read_points(store, scope, with_vectors=True)
            if points_digest(before) != change.previous_points_sha256:
                raise ValueError(
                    "The restored target differs from the approved native inventory"
                )
        artifact.verified_manifest()
        target: dict[str, object] = {
            "target_id": str(target_id),
            "label": label,
            "native_scope": COLLECTION,
            "baseline_sha256": artifact.sha256,
            "staged": True,
        }
        save_private(directory / "registration.json", target)
        save_private(
            directory / "stopped.json",
            {
                "instance": instance,
                "target_id": str(target_id),
                "image_sha256": image,
                "comparison_sha256": change.comparison_sha256,
                "native_sha256": sha256(
                    cold_manifest(state, byte_limit=COPY_BUDGET)
                ).hexdigest(),
            },
        )
        return target


def _load(path: Path) -> dict[str, object]:
    return record(json.loads(path.read_bytes()))


def apply_target(
    directory: Path,
    plan: dict[str, object],
    image: str,
    publication: dict[str, object],
    port: int,
    owner: RepairOwner,
    journal: AttemptJournal,
) -> None:
    """Consume one independently authorized permit and retain every outcome.

    Stage the exact set on a private copy under the stopped-target lease.
    Verify all native effects and capture before promoting both stores at
    once. Distinguish an isolated staging rejection from uncertain
    promotion, and persist the receipt without retrying either operation.
    """
    with stopped_target(directory) as instance:
        stopped = _load(directory / "stopped.json")
        target = UUID(text(stopped["target_id"]))
        change, comparison = _precondition(plan, target, image)
        scope = _history(comparison.baseline)
        expected = text(stopped["native_sha256"])
        if (
            stopped["instance"] != instance
            or stopped["image_sha256"] != image
            or stopped["comparison_sha256"] != change.comparison_sha256
            or sha256(
                cold_manifest(directory / "state", byte_limit=COPY_BUDGET)
            ).hexdigest()
            != expected
            or (directory / "receipt.json").exists()
            or (directory / "promotion").exists()
        ):
            raise ValueError(
                "The stopped target no longer matches its registration"
            )
        reference = record(publication["reference"])
        grant = owner.call(
            "claim",
            data={
                "experiment": text(reference["id"]),
                "revision": text(reference["revision"]),
                "target": str(target),
            },
        )
        receipt: dict[str, object] = {
            "application_id": text(grant["application_id"]),
            "commit": "rejected",
            "before_points_sha256": None,
            "after_points_sha256": None,
            "mutation_events": [],
        }
        try:
            with staged_target_state(
                directory, expected_manifest_sha256=expected
            ) as stage:
                with _stores(stage.path, port) as store:
                    capture = MemScope(
                        url=journal.origin,
                        token=journal.capture["sdk"]["token"],
                    )
                    try:
                        backend = journal.capture["backend"]["id"]
                        if (
                            not capture.wait_until_ready(3)
                            or capture.instrument(store) is not store
                            or capture.source_of(store) != backend
                        ):
                            raise ValueError(
                                "The target has no qualified mutation capture"
                            )
                        before = read_points(store, scope, with_vectors=True)
                        before_digest = points_digest(before)
                        receipt["before_points_sha256"] = before_digest
                        change.require_match(grant, before_digest)
                        after_digest = points_digest(
                            replace_on_copy(
                                store, scope, before, comparison.replacements
                            )
                        )
                    finally:
                        completed = capture.finish()
                events = confirmed_replacements(
                    journal, completed, comparison, directory / "mutation.json"
                )

                def authorize_promotion() -> None:
                    allowed = owner.call(
                        "authorize_promotion",
                        data={"application_id": receipt["application_id"]},
                    )
                    if allowed["state"] != "applying":
                        raise ValueError(
                            "The owner did not authorize native promotion"
                        )
                    change.require_match(grant, before_digest)
                    receipt["commit"] = "unknown"

                manifest = stage.promote(before_promote=authorize_promotion)
            with (directory / "committed-manifest.json").open("xb") as output:
                output.write(manifest)
                output.flush()
                os.fsync(output.fileno())
            comparison.baseline.verified_manifest()
            receipt["mutation_events"] = events
            receipt["after_points_sha256"] = after_digest
            receipt["commit"] = "committed"
        finally:
            original = sys.exception()
            try:
                save_private(directory / "receipt.json", receipt)
                recorded = owner.call("record", data=receipt)
                save_private(directory / "application.json", recorded)
                if recorded["state"] != receipt["commit"]:
                    raise ValueError(
                        "The owner returned a different commitment"
                    )
            except Exception as error:
                if original is None:
                    raise
                original.add_note(
                    f"Recording the native outcome also failed: {error}"
                )


def recheck_target(
    directory: Path,
    plan: dict[str, object],
    digest: str,
    image: str,
    port: int,
    owner: RepairOwner,
    journal: AttemptJournal,
) -> dict[str, object]:
    """Run fresh checks on the actual applied target, without a second update."""
    with stopped_target(directory) as instance:
        if _load(directory / "stopped.json")["instance"] != instance:
            raise ValueError("The applied target deployment has changed")
        receipt = _load(directory / "receipt.json")
        if (
            receipt["commit"] != "committed"
            or promotion_state(directory) != "promoted"
        ):
            raise ValueError("A fresh check requires a verified native commit")
        target = AppliedTarget(
            directory / "state",
            directory / "committed-manifest.json",
            text(receipt["after_points_sha256"]),
        )
        _, approved, original = write_recovery_inputs(plan)
        arm = Arm(
            "treatment",
            journal,
            "MEMSCOPE_RECHECK_DATABASE_URL",
            directory / "fresh",
        )
        enrolled = Enrollment.prepare(
            owner.binary, arm, plan, approved, original, target
        )
        application = {"application_id": receipt["application_id"]}
        prepared = owner.call(
            "prepare_recheck", data={**application, "arm": enrolled.plan}
        )
        save_private(directory / "recheck-plan.json", prepared)
        with TemporaryDirectory(prefix="target-recheck-") as scratch:
            with target.clone(Path(scratch)) as applied:
                _, review = enrolled.execute(
                    owner.binary,
                    plan,
                    image,
                    Path(scratch),
                    port,
                    digest,
                    {
                        "records": plan["records"],
                        "comparison": {
                            "task_entry_points_sha256": target.points_sha256
                        },
                    },
                    applied,
                )
        binding = review.binding(owner.binary, sys.stdin.buffer)
        save_private(directory / "recheck-binding.json", binding)
        result = owner.call("recheck", data={**application, "binding": binding})
        save_private(directory / "recheck.json", result)
        record_usage(
            owner.binary,
            owner.origin,
            directory / "fresh" / "execution.json",
            {"kind": "recheck", **application},
        )
        return result


def main() -> None:
    """Prepare, apply or recheck one verified Mem0 target via the local worker."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "apply", "recheck"))
    parser.add_argument("plan", type=Path)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--label")
    parser.add_argument("--port", type=int, default=MODEL_PORT)
    args = parser.parse_args()
    if not args.target.is_absolute() or not 0 < args.port <= 65535:
        parser.error("Use an absolute target directory and valid loopback port")
    content = args.plan.read_bytes()
    digest = sha256(content).hexdigest()
    plan = record(json.loads(content))
    publication = _load(args.comparison / "publication.json")
    report = _load(args.comparison / "verification.json")
    verification = record(report["verification"])
    admitted = record(record(verification["admission"])["plan"])
    if (
        report["plan_sha256"] != digest
        or sha256(Path(text(plan["comparison_file"])).read_bytes()).hexdigest()
        != admitted["comparison_sha256"]
        or not qualifies_repair(verification["outcome"])
        or publication["outcome"] != verification["outcome"]
        or not publication.get("recovery")
        or record(publication["reference"])["id"] != admitted["id"]
    ):
        parser.error(
            "Use the exact plan and verified published memory correction"
        )
    image = text(admitted["image_sha256"])
    if (
        not IMAGE_ID.fullmatch(image)
        or docker(["image", "inspect", "--format", "{{.Id}}", image])
        .stdout.decode()
        .strip()
        != image
    ):
        parser.error("The verified application image is unavailable")
    if args.action == "prepare":
        if not args.label:
            parser.error("Supply a dedicated target name using --label")
        target = prepare_target(args.target, plan, image, args.label, args.port)
        print(json.dumps(target))
        return

    verify_models(f"http://127.0.0.1:{args.port}/v1")
    owner = RepairOwner(
        Path(os.environ["MEMSCOPE_WORKER"]),
        os.environ["DATABASE_URL"],
        os.environ["MEMSCOPE_RECHECK_DATABASE_URL"],
    )
    journal = AttemptJournal.from_environment()
    if args.action == "apply":
        apply_target(
            args.target, plan, image, publication, args.port, owner, journal
        )
        print("Native commit recorded. Fresh verification is still required.")
    else:
        result = recheck_target(
            args.target, plan, digest, image, args.port, owner, journal
        )
        print(json.dumps(result))
        if result["state"] != "verified":
            raise SystemExit(1)


if __name__ == "__main__":
    main()

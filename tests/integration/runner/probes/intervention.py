"""Confirm one native replacement on a fresh, quiescent Mem0 copy."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from backends.mem0.suite.snapshots.paired import PairedSnapshot, restore_pair
from backends.mem0.suite.snapshots.replacement import points_digest, read_points
from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import model_url

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items
from runner.probes.history import observed
from runner.probes.plan import ProbePlan, digest, read


def prepare(plan_path: Path, output: Path) -> None:
    """Verify the exact precondition, update once, then seal the observed state.

    The control remains the untouched paired snapshot. The edit is observable
    but never executed on a source collection. The treatment manifest is only
    published to the comparison stage after its mutation receipt is verified.
    """
    from transport.http import SOURCE_ID

    plan = ProbePlan.load(plan_path)
    comparison = plan.comparison
    baseline = comparison.baseline
    binding = baseline.verified_manifest()["workload"]
    address = model_url()
    if verify_models(address) != plan.inventory["models"]:
        raise ValueError("The source models changed")
    output.mkdir(mode=0o700)
    bundle = output / "native"
    port = int(os.environ["QDRANT_PORT"])
    with (
        TemporaryDirectory() as scratch,
        restore_pair(
            baseline,
            binding,
            scratch=Path(scratch),
            base_url=address,
            qdrant_port=port,
        ) as store,
        observed(store, output),
    ):
        before = read_points(store, binding.scope, with_vectors=True)
        if points_digest(before) != plan.inventory["points_sha256"]:
            raise ValueError("The complete native precondition changed")
        _, receipt = comparison.prepare_arm(
            "treatment", store, binding, before, bundle, port, address
        )
    journal = output / "journal.json"
    mutation = comparison.mutation_reference(
        items(read(journal)["events"]), "treatment", SOURCE_ID
    )
    baseline.verified_manifest()
    artifact = PairedSnapshot(bundle, digest(bundle / "manifest.json"))
    if artifact.verified_manifest()["workload"] != binding:
        raise ValueError("The treatment belongs to a different history")
    save_private(
        output / "prepared.json",
        {
            **receipt,
            "mutation_event": mutation,
            "journal_sha256": digest(journal),
            "treatment_sha256": artifact.sha256,
        },
    )


def main() -> None:
    """Accept only an operator-supplied local plan and fresh output path."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.plan, args.output)


if __name__ == "__main__":
    main()

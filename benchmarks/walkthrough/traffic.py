"""Select only user inputs or original historical turns for the Benchmark Agent."""

import os
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from memscope_runner.fields import text
from memscope_runner.worker import read, save_private

from benchmarks.loaders.scenario import scenario, simulate
from benchmarks.preparation.manifest import load_manifest
from benchmarks.preparation.selection import prepare_cases
from benchmarks.repair.prepare import prepare
from benchmarks.repair.traffic import Traffic
from benchmarks.runner.deployment import MODEL_PORT, Journal
from benchmarks.runner.image import ROOT
from benchmarks.runner.mem0.extraction_control import ExtractionControl


@dataclass(frozen=True)
class Source:
    """An owner-installed source. A browser selection can never supply a path."""

    title: str
    description: str
    path: Path
    selector: str | None = None
    timeout: int = 900
    extraction_fixture: Path | None = None

    def admit(self, root: Path) -> Traffic:
        """Keep the original workload and provenance without exporting labels."""
        target = root / "input.json"
        extraction = None
        update_count = None
        if self.selector is None:
            history, update_count = simulate(self.path)
            save_private(target, {"history": asdict(history)})
            if self.extraction_fixture is not None:
                extraction = ExtractionControl.load(
                    self.extraction_fixture, history
                )
                save_private(
                    root / "extraction-control.json",
                    {"source": extraction.source, "memory": extraction.memory},
                )
        else:
            manifest = load_manifest(self.path)
            prepared = prepare_cases(
                manifest,
                ROOT / "benchmarks/data" / manifest.file,
                root / "prepared",
                (self.selector,),
                export_labels=False,
            )[self.selector]
            prepared.input.rename(target)
            prepared.provenance.rename(root / "provenance.json")
            prepared.input.parent.rmdir()
            (root / "prepared").rmdir()
        return Traffic(
            live=self.selector is None,
            transcript=root / "conversation.jsonl",
            timeout=self.timeout,
            extraction=extraction,
            update_count=update_count,
        )


def sources() -> dict[str, Source]:
    """Reuse pinned loader selections and local, data-only scenario files."""
    choices = {}
    for path in sorted((ROOT / "benchmarks/scenarios").glob("*.json")):
        fields = scenario(path)
        choices[path.stem] = Source(
            text(fields["title"]),
            text(fields["description"]),
            path,
            extraction_fixture=(
                ROOT / "benchmarks/controls/kestrel-extraction.json"
                if path.stem == "dispatch"
                else None
            ),
        )
    seen = set()
    for path in sorted((ROOT / "benchmarks/manifests").glob("dev-*.json")):
        manifest = load_manifest(path)
        if not (ROOT / "benchmarks/data" / manifest.file).is_file():
            continue
        for index, selector in enumerate(manifest.task_ids, 1):
            key = (
                manifest.dataset,
                selector,
                manifest.session_count,
            )
            if key in seen:
                continue
            seen.add(key)
            label = path.stem.removeprefix("dev-").replace("-", " ").title()
            choices[f"{path.stem}-{index}"] = Source(
                f"{label} · {index}",
                f"{manifest.dataset.variant} · Original conversation history",
                path,
                selector,
                manifest.timeout_seconds,
            )
    return choices


def capture(
    owner: Journal, root: Path, source: Source, *, protect_replies: bool = False
) -> None:
    """Use the ordinary Target and capture one sealed, native checkpoint."""
    traffic = source.admit(root)
    if protect_replies:
        traffic = replace(
            traffic, protection_check=read(root / "approval.json")
        )
    with owner.owner():
        prepare(
            "capture",
            root / "input.json",
            root / "origin",
            owner.attempt,
            MODEL_PORT,
            traffic=traffic,
        )


if __name__ == "__main__":
    owner = Journal(
        Path.cwd(),
        os.environ["MEMSCOPE_URL"],
        os.environ["MEMSCOPE_READ_TOKEN"],
        os.environ["DATABASE_URL"],
    )
    capture(
        owner,
        Path(sys.argv[1]),
        sources()[sys.argv[2]],
        protect_replies=sys.argv[3] == "protect",
    )

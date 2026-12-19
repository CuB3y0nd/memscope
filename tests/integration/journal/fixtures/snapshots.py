"""Check exact failure responses from the real private snapshot worker."""

from pathlib import Path

from transport.http import WireObject

from benchmarks.runner import snapshot


def import_snapshot(
    directory: Path, manifest: WireObject, error: str | None = None
) -> WireObject:
    """Run the real importer while allowing a test to name one expected rejection."""
    if error is None:
        return snapshot.import_snapshot(directory, manifest)
    try:
        snapshot.import_snapshot(directory, manifest)
    except ValueError as failure:
        assert error in str(failure), failure
        return {}
    raise AssertionError("Unexpected snapshot admission")

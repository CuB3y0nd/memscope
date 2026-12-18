"""Enroll approved native repair workloads and review their actual evidence."""

from pathlib import Path

SCENARIOS = {
    path.stem: path
    for path in sorted(Path(__file__).with_name("scenarios").glob("*.json"))
}

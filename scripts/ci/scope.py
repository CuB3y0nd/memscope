"""Select CI checks for the change from a Git base commit to HEAD."""

import argparse
import os
import re
import subprocess
import sys

CHECKS = ("rust", "python", "browser")
DOCUMENTATION = {
    "AGENTS.md",
    "CONTRIBUTING.md",
    "GLOSSARY.md",
    "README.md",
    "SECURITY.md",
    "benchmarks/README.md",
    "examples/reference-agent/README.md",
    "python/sdk/README.md",
    "tests/integration/backends/mem0/README.md",
    "tests/integration/frameworks/README.md",
}


def changed_paths(base: str) -> list[str] | None:
    """Collect paths changed between an ancestor commit and the tested HEAD.

    A rename contributes both paths. Return None when history cannot prove
    the range so the caller can run all checks.
    """
    if re.fullmatch(r"[0-9a-f]{40}", base) is None:
        return None
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", base, "HEAD"],
        capture_output=True,
        check=False,
    )
    if ancestor.returncode:
        return None
    # Check both sides of a rename so moving source into docs still runs its tests.
    diff = subprocess.run(
        [
            "git",
            "diff",
            "--no-renames",
            "--name-only",
            "-z",
            base,
            "HEAD",
            "--",
        ],
        capture_output=True,
        check=False,
    )
    if diff.returncode:
        return None
    return [os.fsdecode(path) for path in diff.stdout.split(b"\0") if path]


def select_checks(paths: list[str]) -> set[str]:
    """Select affected check groups from the complete change.

    Source paths add their dependent checks. A path outside the recognized
    scopes selects the full suite. A change confined to known documentation
    paths yields an empty selection.
    """
    selected: set[str] = set()
    for path in paths:
        if path in DOCUMENTATION or (
            path.startswith("docs/") and path.endswith(".md")
        ):
            continue
        if path.startswith(
            (
                "crates/memscope-cli/",
                "crates/memscope-core/",
                "crates/memscope-server/",
            )
        ) or (path in {"Cargo.toml", "Cargo.lock", "rust-toolchain.toml"}):
            selected.update(("rust", "browser"))
        elif path.startswith("web/"):
            selected.add("browser")
        elif (
            path.startswith("tests/integration/journal/")
            or path == ".python-version"
        ):
            selected.update(("python", "browser"))
        elif (
            path.startswith(
                (
                    "benchmarks/",
                    "examples/reference-agent/",
                    "python/sdk/",
                    "python/runner/",
                    "tests/benchmarks/",
                    "tests/integration/backends/",
                    "tests/integration/frameworks/",
                )
            )
            or path == "ruff.toml"
        ):
            selected.add("python")
        else:
            # Shared contracts, infrastructure and new paths need full validation.
            return set(CHECKS)
    return selected


def main() -> None:
    """Print boolean outputs for the GitHub Actions check steps."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Base SHA from the GitHub event.")
    paths = changed_paths(parser.parse_args().base)
    if paths is None:
        print(
            "CI base unavailable or incomparable. Run all checks.",
            file=sys.stderr,
        )
        selected = set(CHECKS)
    else:
        selected = select_checks(paths)
    for check in CHECKS:
        print(f"{check}={str(check in selected).lower()}")


if __name__ == "__main__":
    main()

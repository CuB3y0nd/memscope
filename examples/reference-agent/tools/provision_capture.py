"""Provision server registration and SDK scope for one disposable Target."""

import argparse
import json
import os
from pathlib import Path


def _private_file(path: Path, content: str) -> None:
    """Write one owner-only deployment file without replacing an existing one."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(content)


def main() -> None:
    """Pair the Journal's private registration with SDK credential references."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path, help="New Journal registration.")
    parser.add_argument("sdk", type=Path, help="New SDK connection file.")
    parser.add_argument("journal_url", help="Journal origin.")
    parser.add_argument("target", help="Deployment identity for this replay.")
    parser.add_argument(
        "--complete-context-mapping",
        action="store_true",
        help="Qualify the Reference Target's supported tool-free capture boundary.",
    )
    args = parser.parse_args()
    profile_path = Path(__file__).resolve().parents[1] / "memory-profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    backend, execution = f"{args.target}-backend", f"{args.target}-execution"
    config = {
        "journal_url": args.journal_url,
        "backend": {
            "id": backend,
            "ingest_token": os.environ["MEMSCOPE_BACKEND_TOKEN"],
        },
        "execution": {
            "id": execution,
            "ingest_token": os.environ["MEMSCOPE_EXECUTION_TOKEN"],
        },
        "backend_profile": profile,
        "complete_context_mapping": args.complete_context_mapping,
    }
    _private_file(args.journal, json.dumps(config) + "\n")
    sdk = "\n".join(
        (
            "version = 1",
            f"journal_url = {json.dumps(args.journal_url)}",
            f"target = {json.dumps(args.target)}",
            "",
            "[execution]",
            f"id = {json.dumps(execution)}",
            'token_env = "MEMSCOPE_EXECUTION_TOKEN"',
            "capture_input = true",
            "capture_output = true",
            "capture_request = true",
            "",
            "[backends.primary]",
            f"id = {json.dumps(backend)}",
            'token_env = "MEMSCOPE_BACKEND_TOKEN"',
            f"adapter = {json.dumps(profile['adapter'])}",
            f"version = {json.dumps(profile['version'])}",
            "",
        )
    )
    _private_file(args.sdk, sdk)


if __name__ == "__main__":
    main()

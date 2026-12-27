"""Provision server registration and SDK scope for one disposable Target."""

import argparse
import json
import os
import secrets
from pathlib import Path


def _private_file(path: Path, content: str) -> None:
    """Write one owner-only deployment file without replacing an existing one."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(content)


def main() -> None:
    """Register separate source grants and the Target's SDK token."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path, help="New Journal registration.")
    parser.add_argument("target", help="Deployment identity for this replay.")
    parser.add_argument(
        "--complete-context-mapping",
        action="store_true",
        help="Qualify the Benchmark Agent's supported tool-free capture boundary.",
    )
    parser.add_argument(
        "--protected-revisions",
        action="store_true",
        help="Enable revision reporting for a separately registered native lifecycle.",
    )
    parser.add_argument(
        "--trusted-change-writer",
        action="store_true",
        help="Authorize the local replay supervisor's administrative entry.",
    )
    args = parser.parse_args()
    profile_path = Path(__file__).resolve().parents[1] / "memory-profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    if args.protected_revisions:
        profile["observations"].append("recall_revision")
    backend, execution = f"{args.target}-backend", f"{args.target}-execution"
    config = {
        "sdk": {
            "token": os.environ["MEMSCOPE_SDK_TOKEN"],
            "sources": "both",
        },
        "execution_capture": dict.fromkeys(
            ("input", "output", "request"), True
        ),
        "backend": {
            "id": backend,
            "ingest_token": secrets.token_urlsafe(32),
        },
        "execution": {
            "id": execution,
            "ingest_token": secrets.token_urlsafe(32),
        },
        "backend_profile": profile,
        "complete_context_mapping": args.complete_context_mapping,
    }
    if args.trusted_change_writer:
        config["execution_authentication"] = {
            "issuer": "benchmark-supervisor",
            "method": "local_owner",
            "trusted_change_subject": "scenario-change-writer",
        }
    _private_file(args.journal, json.dumps(config) + "\n")


if __name__ == "__main__":
    main()

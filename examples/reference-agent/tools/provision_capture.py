"""Provision separate capture grants for one disposable reference Target."""

import argparse
import json
import os
import secrets
from pathlib import Path


def main() -> None:
    """Write an owner-only configuration shared by the Journal and Target."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="New connection file.")
    parser.add_argument("journal_url", help="Journal origin.")
    parser.add_argument("target", help="Deployment identity for this replay.")
    args = parser.parse_args()
    profile = Path(__file__).resolve().parents[1] / "memory-profile.json"
    config = {
        "journal_url": args.journal_url,
        "backend": {
            "id": f"{args.target}-backend",
            "ingest_token": secrets.token_urlsafe(24),
        },
        "execution": {
            "id": f"{args.target}-execution",
            "ingest_token": secrets.token_urlsafe(24),
        },
        "backend_profile": json.loads(profile.read_text(encoding="utf-8")),
    }
    descriptor = os.open(args.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        json.dump(config, output)
        output.write("\n")


if __name__ == "__main__":
    main()

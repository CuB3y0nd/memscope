"""Run one controlled Mem0 check against local, disposable storage."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from ollama import Client
from replay.memory.store import connect_store, open_store
from replay.profile import PROFILE

from benchmarks.inputs.prepared import read_workload
from suite.native import lifecycle
from suite.native.reset import verify_reset
from suite.native.retention import verify_retention
from suite.native.retrieval_lifecycle import verify_retrieval_lifecycle
from suite.native.update_evidence import verify_update_evidence
from suite.observations.capture import verify_capture
from suite.observations.continuation import verify_continuation
from suite.observations.extraction import probe_extraction
from suite.snapshots.verification import verify_snapshot


def local_model_url(value: str) -> str:
    """Require a direct loopback Ollama endpoint."""
    url = urlsplit(value)
    if (
        url.scheme != "http"
        or url.netloc != f"127.0.0.1:{url.port}"
        or url.path not in ("", "/")
        or url.query
        or url.fragment
    ):
        raise argparse.ArgumentTypeError(
            "Use an Ollama endpoint such as http://127.0.0.1:11434"
        )
    return value


def restrict_connections(ports: set[int]) -> list[object]:
    """Block and report Python TCP connections outside the two test endpoints."""
    blocked: list[object] = []

    def audit(event: str, args: tuple[object, ...]) -> None:
        if event != "socket.connect":
            return
        address = args[1]
        if isinstance(address, tuple) and (
            address[0] != "127.0.0.1" or address[1] not in ports
        ):
            blocked.append(address)
            raise PermissionError(
                "Native controls allow only the local Qdrant and Ollama ports"
            )

    sys.addaudithook(audit)
    return blocked


def verify_models(ollama_url: str) -> dict[str, str]:
    """Check the local extraction and embedding digests against the replay profile."""
    installed = {
        model.model: model.digest
        for model in Client(
            host=ollama_url, trust_env=False, follow_redirects=False
        )
        .list()
        .models
    }
    required = {
        PROFILE["extraction"]["tag"]: PROFILE["extraction"]["digest"],
        PROFILE["embedding"]["tag"]: PROFILE["embedding"]["digest"],
    }
    for tag, digest in required.items():
        if installed.get(tag) != digest:
            raise ValueError(
                f"Install the pinned local Ollama model {tag} with digest {digest}"
            )
    return required


def main() -> None:
    """Run the requested check and write its local report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=(
            "capture",
            "continuation",
            "extraction",
            "update",
            "delete",
            "verify",
            "reset",
            "retention",
            "snapshot",
            "retrieval-lifecycle",
        ),
    )
    parser.add_argument(
        "--input", type=Path, help="Prepared history and task input"
    )
    parser.add_argument(
        "--fixture-embeddings",
        action="store_true",
        help="Use controlled vectors for the native snapshot check.",
    )
    parser.add_argument("--scratch", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--qdrant-port", required=True, type=int)
    parser.add_argument("--ollama-url", required=True, type=local_model_url)
    args = parser.parse_args()
    if (args.stage == "extraction") != (args.input is not None):
        parser.error(
            "--input is required for extraction and only accepted there"
        )
    if args.fixture_embeddings and args.stage != "snapshot":
        parser.error("--fixture-embeddings is only accepted for snapshot")
    ollama_port = urlsplit(args.ollama_url).port
    assert ollama_port is not None
    allowed_ports = {args.qdrant_port}
    if not args.fixture_embeddings and args.stage != "retrieval-lifecycle":
        allowed_ports.add(ollama_port)
    blocked = restrict_connections(allowed_ports)

    if args.input is not None:
        history, task = read_workload(args.input)
        models = verify_models(args.ollama_url)
        with open_store(
            args.scratch / "extraction.sqlite",
            args.ollama_url,
            args.qdrant_port,
        ) as (store, _):
            probe_extraction(store, history, task, models, args.report)
        assert not blocked, f"Unexpected connection attempts: {blocked}"
        return

    checks: dict[str, object]
    if args.stage == "capture":
        models = verify_models(args.ollama_url)
        with open_store(
            args.scratch / "capture.sqlite", args.ollama_url, args.qdrant_port
        ) as (store, collection):
            checks = verify_capture(store, collection)
        checks["model_digests"] = models
    elif args.stage == "reset":
        verify_models(args.ollama_url)
        checks = verify_reset(args.scratch, args.ollama_url, args.qdrant_port)
    elif args.stage == "retention":
        checks = verify_retention(args.scratch)
    elif args.stage == "retrieval-lifecycle":
        checks = verify_retrieval_lifecycle(
            args.scratch, args.ollama_url, args.qdrant_port
        )
    elif args.stage == "snapshot":
        if not args.fixture_embeddings:
            verify_models(args.ollama_url)
        checks = verify_snapshot(
            args.scratch,
            args.ollama_url,
            args.qdrant_port,
            fixture_embeddings=args.fixture_embeddings,
        )
    elif args.stage == "continuation":
        verify_models(args.ollama_url)
        checks = verify_continuation(
            args.scratch, args.ollama_url, args.qdrant_port
        )
    else:
        store = connect_store(
            args.scratch / "lifecycle.sqlite",
            args.ollama_url,
            args.qdrant_port,
            "native_lifecycle",
        )
        checks = lifecycle.run(
            store, args.stage, args.scratch / "identities.json"
        )
        if args.stage == "update":
            checks["version_transition"] = verify_update_evidence(
                args.scratch, args.ollama_url, args.qdrant_port
            )

    assert not blocked, f"Unexpected connection attempts: {blocked}"
    with args.report.open("x", encoding="utf-8") as report:
        json.dump(checks, report, indent=2)
        report.write("\n")
    print(f"Passed native Mem0 {args.stage} checks")


if __name__ == "__main__":
    main()

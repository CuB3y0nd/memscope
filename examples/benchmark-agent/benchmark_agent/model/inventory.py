"""Verify that the host model service uses the pinned llama.cpp artifacts."""

import argparse
import json
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

from benchmark_agent.profile import MODELS, Model, model_url, verify_gguf

_MAX_INVENTORY_BYTES = 256 * 1024


def _verify_model(entry: dict[str, object], model: Model) -> None:
    """Verify the advertised launch arguments and the local GGUF bytes."""
    status = entry.get("status")
    arguments = status.get("args") if isinstance(status, dict) else None
    if (
        entry.get("owned_by") != "llamacpp"
        or not isinstance(arguments, list)
        or not all(isinstance(argument, str) for argument in arguments)
    ):
        raise ValueError(
            f"Expected a local llama.cpp preset for {model['name']}"
        )

    def option(name: str) -> str:
        if arguments.count(name) == 1:
            position = arguments.index(name) + 1
            if position < len(arguments):
                return str(arguments[position])
        raise ValueError(f"Missing {name} for {model['name']}")

    if (
        option("--ctx-size") != str(model["context_tokens"])
        or option("--parallel") != "1"
        or "--no-context-shift" not in arguments
        or "--no-cache-prompt" not in arguments
        or option("--cache-ram") != "0"
    ):
        raise ValueError(f"Context configuration differs for {model['name']}")
    if "dimensions" in model:
        if (
            "--embeddings" not in arguments
            or option("--pooling") != "last"
            or option("--batch-size") != str(model["context_tokens"])
            or option("--ubatch-size") != str(model["context_tokens"])
        ):
            raise ValueError(
                "The embedding preset must process the full context with last-token pooling"
            )
    elif option("--reasoning") != "off":
        raise ValueError(f"Reasoning settings differ for {model['name']}")
    verify_gguf(Path(option("--model")), model)


def verify_models(
    base_url: str, models: tuple[Model, ...] = MODELS
) -> dict[str, object]:
    """Read a bounded inventory from the trusted host and validate its artifacts.

    The router supplies the reported launch arguments. Local file checks
    confirm the configured artifact bytes. No generation request is sent.
    """
    endpoint = urlsplit(model_url(base_url))
    assert endpoint.hostname is not None
    with closing(
        HTTPConnection(endpoint.hostname, endpoint.port, timeout=5)
    ) as server:
        server.request("GET", endpoint.path + "/models")
        with server.getresponse() as response:
            if response.status != 200:
                raise ValueError(
                    f"Model inventory returned HTTP {response.status}"
                )
            raw = response.read(_MAX_INVENTORY_BYTES + 1)
    if len(raw) > _MAX_INVENTORY_BYTES:
        raise ValueError("Model inventory exceeds its size limit")
    data = json.loads(raw)
    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Invalid llama.cpp model inventory")
    digests = {}
    for model in models:
        name = model["name"]
        matches = [
            entry
            for entry in entries
            if isinstance(entry, dict) and entry.get("id") == name
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one llama.cpp preset named {name}")
        _verify_model(matches[0], model)
        digests[name] = model["sha256"]
    return {"model_digests": digests, "model_runtime": "llama.cpp"}


def main() -> None:
    """Print verified model metadata for the replay owner."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    args = parser.parse_args()
    try:
        print(json.dumps(verify_models(args.base_url)))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Local model preflight failed: {error}\n")


if __name__ == "__main__":
    main()

"""Check the pinned Ollama inventory and report only replay model metadata."""

import argparse
import json
from pathlib import Path

from replay.profile import PROFILE


def _text(value: object) -> str | None:
    """Leave absent or invalid provider metadata unknown."""
    return value if isinstance(value, str) and value.strip() else None


def _server_version(path: Path) -> str | None:
    """Read the optional service version separately from the Python client."""
    try:
        response = json.loads(path.read_bytes())
    except ValueError:
        return None
    return (
        _text(response.get("version")) if isinstance(response, dict) else None
    )


def inventory(tags: Path, version: Path) -> dict[str, object]:
    """Verify pinned identities and retain only the selected provider metadata.

    Raises:
        OSError: A provider response file cannot be read.
        ValueError: The inventory is malformed or conflicts with the profile.
    """
    response: object = json.loads(tags.read_bytes())
    if not isinstance(response, dict) or not isinstance(
        models := response.get("models"), list
    ):
        raise ValueError("Invalid Ollama model inventory")
    embedding = PROFILE["embedding"]
    required = {
        model["tag"]: model["digest"]
        for model in (PROFILE["extraction"], embedding, PROFILE["answer"])
    }
    digests: dict[str, str] = {}
    quantization: dict[str, str | None] = {}
    dimensions = None
    for model in models:
        if (
            not isinstance(model, dict)
            or not isinstance(name := model.get("name"), str)
            or not name
        ):
            raise ValueError("Invalid Ollama model inventory entry")
        if name not in required:
            continue
        if name in digests:
            raise ValueError(f"Duplicate model in Ollama inventory: {name}")
        digests[name] = model.get("digest", "")
        details = model.get("details")
        if not isinstance(details, dict):
            details = {}
        quant = _text(details.get("quantization_level"))
        quantization[name] = None if quant == "unknown" else quant
        if name == embedding["tag"]:
            length = details.get("embedding_length")
            if type(length) is int and length > 0:
                dimensions = length

    unmatched = sorted(
        tag for tag in required if digests.get(tag) != required[tag]
    )
    if unmatched:
        raise ValueError(
            "Local model missing or digest differs from model-profile.json: "
            + ", ".join(unmatched)
        )
    expected = embedding["dimensions"]
    if dimensions is not None and dimensions != expected:
        raise ValueError(
            "Embedding dimensions differ from model-profile.json: "
            f"Ollama reports {dimensions}, expected {expected}."
        )
    return {
        "model_digests": digests,
        "ollama_preflight": {
            "server_version": _server_version(version),
            "quantization": quantization,
            "embedding_dimensions": dimensions,
        },
    }


def main() -> None:
    """Print a trace projection or an actionable preflight error."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tags", type=Path)
    parser.add_argument("version", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(inventory(args.tags, args.version)))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Ollama preflight failed: {error}\n")


if __name__ == "__main__":
    main()

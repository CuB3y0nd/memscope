"""Check the pinned Ollama inventory and report only replay model metadata."""

import json
import sys
from pathlib import Path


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


def main() -> None:
    """Verify installed model digests and print private trace fields as JSON."""
    tags, version = map(Path, sys.argv[1:])
    profile = Path(__file__).resolve().parents[1] / "model-profile.json"
    roles = json.loads(profile.read_bytes())
    required = {entry["tag"]: entry["digest"] for entry in roles.values()}
    digests: dict[str, str] = {}
    quantization: dict[str, str | None] = {}
    dimensions = None
    for model in json.loads(tags.read_bytes())["models"]:
        name = model["name"]
        if name not in required:
            continue
        if name in digests:
            sys.exit(f"Duplicate model in Ollama inventory: {name}")
        digests[name] = model.get("digest", "")
        details = model.get("details")
        if not isinstance(details, dict):
            details = {}
        quantization[name] = _text(details.get("quantization_level"))
        if name == roles["embedding"]["tag"]:
            length = details.get("embedding_length")
            if type(length) is int and length > 0:
                dimensions = length

    unmatched = sorted(
        tag for tag in required if digests.get(tag) != required[tag]
    )
    if unmatched:
        sys.exit(
            "Local model missing or digest differs from model-profile.json: "
            + ", ".join(unmatched)
        )
    expected = roles["embedding"]["dimensions"]
    if dimensions is not None and dimensions != expected:
        sys.exit(
            "Embedding dimensions differ from model-profile.json: "
            f"Ollama reports {dimensions}, expected {expected}."
        )
    print(
        json.dumps(
            {
                "model_digests": digests,
                "ollama_preflight": {
                    "server_version": _server_version(version),
                    "quantization": quantization,
                    "embedding_dimensions": dimensions,
                },
            }
        )
    )


if __name__ == "__main__":
    main()

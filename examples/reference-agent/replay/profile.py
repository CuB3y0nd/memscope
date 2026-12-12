"""The versioned local model configuration for the reference Target."""

import json
from pathlib import Path
from typing import TypedDict, cast


class Model(TypedDict):
    """Pinned identity of an installed Ollama model.

    Attributes:
        tag: Name used by Ollama to select the model.
        digest: Expected immutable digest checked by the replay launcher.
    """

    tag: str
    digest: str


class Extraction(Model):
    """Model used by the native Mem0 extraction request.

    Attributes:
        max_tokens: Maximum generated tokens for a single extraction call.
    """

    max_tokens: int


class Embedding(Model):
    """Embedding model paired with its native collection dimension.

    Attributes:
        dimensions: Vector size configured for both the embedder and Qdrant.
    """

    dimensions: int


class Answer(Model):
    """Model used by the reference agent after recall.

    Attributes:
        options: Pinned Ollama generation options passed by the model client.
    """

    options: dict[str, int]


class ModelProfile(TypedDict):
    """Separate configurations for the three real model call boundaries."""

    extraction: Extraction
    embedding: Embedding
    answer: Answer


def _load_profile() -> ModelProfile:
    """Read the immutable profile that the deployment pins to model digests."""
    source = Path(__file__).resolve().parents[1] / "model-profile.json"
    data: object = json.loads(source.read_bytes())
    if not isinstance(data, dict) or set(data) != {
        "extraction",
        "embedding",
        "answer",
    }:
        raise ValueError("Expected the three reference model boundaries")
    for role, specific_field in (
        ("extraction", "max_tokens"),
        ("embedding", "dimensions"),
        ("answer", "options"),
    ):
        entry = data[role]
        if not isinstance(entry, dict) or set(entry) != {
            "tag",
            "digest",
            specific_field,
        }:
            raise ValueError(f"Invalid reference model profile for {role}")
        tag, digest = entry["tag"], entry["digest"]
        if (
            not isinstance(tag, str)
            or not tag
            or not isinstance(digest, str)
            or len(digest) != 64
        ):
            raise ValueError(f"Invalid reference model identity for {role}")
        value = entry[specific_field]
        if specific_field == "options":
            if not isinstance(value, dict) or not all(
                type(option) is int for option in value.values()
            ):
                raise ValueError("Invalid answer options")
        elif type(value) is not int or value <= 0:
            raise ValueError(f"Invalid {specific_field}")
    return cast(ModelProfile, data)


PROFILE = _load_profile()

"""The versioned local model configuration for the reference Target."""

from pathlib import Path
from typing import TypedDict

from pydantic import TypeAdapter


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


PROFILE = TypeAdapter(ModelProfile).validate_json(
    (Path(__file__).resolve().parents[1] / "model-profile.json").read_bytes(),
    strict=True,
)

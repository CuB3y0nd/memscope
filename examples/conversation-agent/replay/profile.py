"""The versioned local model configuration for the reference Target."""

from pathlib import Path
from typing import TypedDict

from pydantic import TypeAdapter


class Model(TypedDict):
    """Verified local Ollama identity."""

    tag: str
    digest: str


class Extraction(Model):
    """Extraction model and its token budget."""

    max_tokens: int


class Embedding(Model):
    """Embedding model paired with its native collection dimension."""

    dimensions: int


class Answer(Model):
    """Answer model and the pinned local request options."""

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

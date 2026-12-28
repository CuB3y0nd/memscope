"""The local model configuration shared by the application and its launcher."""

import hashlib
import json
import os
import re
from pathlib import Path
from typing import TypedDict, cast
from urllib.parse import urlsplit

DEFAULT_MODEL_URL = "http://127.0.0.1:8080/v1"
LOCAL_MODEL_KEY = "memscope-local"


class Model(TypedDict):
    """One frozen model alias, GGUF artifact, and context limit."""

    name: str
    file: str
    sha256: str
    context_tokens: int


class Extraction(Model):
    """The generation model used by Mem0 when adding native memories."""

    max_tokens: int


class Embedding(Model):
    """The model and vector dimension shared by Mem0 and Qdrant."""

    dimensions: int


class AnswerSettings(TypedDict):
    """Generation arguments sent to the OpenAI-compatible service."""

    temperature: int
    max_tokens: int
    seed: int


class Answer(Model):
    """The generation model and exact options used for a benchmark task."""

    options: AnswerSettings


class ModelProfile(TypedDict):
    """Separate configurations for extraction, embedding, and task execution."""

    extraction: Extraction
    embedding: Embedding
    answer: Answer


def _load_profile() -> ModelProfile:
    """Load the selected profile or the profiles included with the build."""
    path = Path(
        os.environ.get(
            "MEMSCOPE_MODEL_PROFILE",
            Path(__file__).resolve().parents[1] / "model-profile.json",
        )
    )
    data: object = json.loads(path.read_bytes())
    if not isinstance(data, dict) or set(data) != {
        "extraction",
        "embedding",
        "answer",
    }:
        raise ValueError("Expected extraction, embedding, and answer models")
    for entry in data.values():
        if (
            not isinstance(entry, dict)
            or not isinstance(name := entry.get("name"), str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", name)
            or not isinstance(file := entry.get("file"), str)
            or Path(file).name != file
            or not file.endswith(".gguf")
            or not isinstance(digest := entry.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or type(context := entry.get("context_tokens")) is not int
            or context <= 0
        ):
            raise ValueError("Invalid pinned model profile")
    return cast(ModelProfile, data)


def _unique_models(profile: ModelProfile) -> tuple[Model, ...]:
    """Share one router preset when extraction and answers use the same model."""
    models: list[Model] = []
    for role in ("extraction", "embedding", "answer"):
        model = profile[role]
        existing = next(
            (entry for entry in models if entry["name"] == model["name"]), None
        )
        if existing is None:
            models.append(model)
        elif any(
            existing[key] != model[key]
            for key in ("file", "sha256", "context_tokens")
        ):
            raise ValueError(f"Conflicting model presets named {model['name']}")
    return tuple(models)


PROFILE = _load_profile()
MODELS: tuple[Model, ...] = _unique_models(PROFILE)


def model_url(value: str | None = None) -> str:
    """Return the local OpenAI API base and reject remote provider settings."""
    url = (
        value or os.environ.get("MEMSCOPE_MODEL_URL", DEFAULT_MODEL_URL)
    ).rstrip("/")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in ("127.0.0.1", "::1")
        or not parsed.port
        or parsed.username is not None
        or parsed.path != "/v1"
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "MEMSCOPE_MODEL_URL must be a loopback HTTP URL ending in /v1"
        )
    return url


def verify_gguf(path: Path, model: Model) -> None:
    """Check the original model bytes before using a reported local artifact."""
    if path.name != model["file"]:
        raise ValueError(f"Unexpected GGUF filename for {model['name']}")
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != model["sha256"]:
            raise ValueError(f"GGUF hash differs for {model['name']}")

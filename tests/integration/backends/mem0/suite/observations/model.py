"""Deterministic model input for tests of the real native storage boundary."""

from replay.profile import PROFILE


class FixedEmbeddingClient:
    """Return the pinned dimension without introducing generation variance."""

    def __init__(self, *, host: str) -> None:
        """Accept the configured origin without opening a provider connection."""

    def embed(
        self, *, model: str, input: str | list[str]
    ) -> dict[str, list[list[float]]]:
        """Supply the same supported vector for a request and its replay."""
        assert model == PROFILE["embedding"]["tag"]
        values = [input] if isinstance(input, str) else input
        vector = [1.0] + [0.0] * (PROFILE["embedding"]["dimensions"] - 1)
        return {"embeddings": [vector for _ in values]}

    def list(self) -> dict[str, list[dict[str, str]]]:
        """Declare the pinned embedder used by the native storage control."""
        return {"models": [{"name": PROFILE["embedding"]["tag"]}]}

"""Deterministic embeddings for precise native storage controls."""

from types import SimpleNamespace

from benchmark_agent.profile import PROFILE


class FixedEmbeddingClient:
    """Accept native OpenAI embedding calls with reproducible vectors."""

    def __init__(self, *, api_key: str, base_url: str) -> None:
        """Expose the embeddings resource without opening a connection."""
        self.embeddings = SimpleNamespace(create=self.create)

    def create(
        self,
        *,
        model: str,
        input: list[str],
        encoding_format: str,
        dimensions: int,
    ) -> SimpleNamespace:
        """Return one native-shaped record per input at the pinned dimension."""
        assert model == PROFILE["embedding"]["name"]
        assert (
            encoding_format == "float"
            and dimensions == PROFILE["embedding"]["dimensions"]
        )
        return SimpleNamespace(
            data=[
                SimpleNamespace(
                    index=index, embedding=self.vector(text, dimensions)
                )
                for index, text in enumerate(input)
            ]
        )

    def vector(self, text: str, dimensions: int) -> list[float]:
        """Use a fixed vector for identical and distinct input strings."""
        return [1.0] + [0.0] * (dimensions - 1)

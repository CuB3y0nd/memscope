"""Model and reasoning profile for Kimi subscription work."""

from dataclasses import dataclass


@dataclass(frozen=True)
class KimiProfile:
    """A Kimi membership model whose per-request charge is not exposed."""

    model: str
    reasoning: str

    def rates(self) -> None:
        """Do not invent a token price for included quota or Extra Usage."""
        if self.model not in (
            "kimi-code/kimi-for-coding",
            "kimi-code/k3.1-pro",
        ) or self.reasoning not in ("low", "high", "max"):
            raise ValueError("Unapproved Kimi model or reasoning effort")
        return None

    def estimate(self, usage: dict[str, object]) -> None:
        """Leave pricing unknown for the separate bounded unpriced allowance."""
        return None

"""Frozen standard-speed rates for public subscription experiments.

Credits estimate the cost if all work were metered. Only an independent account
receipt can establish a charge. Never infer a charge from the quota window.
"""

from dataclasses import dataclass
from decimal import Decimal

from memscope_runner.fields import integer

_RATES = {
    # Uncached input, cached input, output per million tokens.
    "gpt-6.3-astra": ("200", "10", "1000"),
    "gpt-6.2-astra": ("200", "10", "1000"),
    "gpt-6-astra": ("250", "25", "1250"),
    "gpt-6-sol": ("50", "5", "250"),
    "gpt-5.6-luna": ("5", "0.5", "30"),
    "gpt-5.6-sol": ("125", "12.5", "750"),
    "gpt-5.6-terra": ("50", "5", "300"),
    "gpt-6-luna": ("2.5", "0.25", "12.5"),
    "gpt-6.1-terra": ("25", "1.25", "125"),
    "gpt-6.1-sol": ("50", "2.5", "250"),
    "gpt-6.2-sol": ("50", "2.5", "250"),
}


@dataclass(frozen=True)
class Profile:
    """A released subscription model and a measured reasoning effort."""

    model: str
    reasoning: str

    def rates(self) -> dict[str, str]:
        """Pin exact prices independently of later changes to the provider page."""
        prompt, cached, output = _RATES[self.model]
        return {
            "source": "https://learn.chatgpt.com/docs/pricing#token-rates",
            "date": "2026-12-20",
            "input": prompt,
            "cached_input": cached,
            "output": output,
        }

    def estimate(self, usage: dict[str, object]) -> Decimal:
        """Split cached tokens out of total input exactly once."""
        prices = self.rates()
        totals = {
            kind: integer(usage[kind + "_tokens"])
            for kind in ("input", "cached_input", "output")
        }
        totals["input"] -= totals["cached_input"]
        if min(totals.values()) < 0:
            raise ValueError("Inconsistent provider token counts")
        return (
            sum(
                (Decimal(prices[k]) * v for k, v in totals.items()),
                start=Decimal(0),
            )
            / 1_000_000
        )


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

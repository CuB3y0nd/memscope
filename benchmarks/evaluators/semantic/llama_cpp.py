"""Local-only provider for independent entailment candidates."""

from benchmarks.evaluators.providers.llama_cpp import LlamaCppModel
from benchmarks.evaluators.semantic.prompt import SCHEMA, SYSTEM, predicate_text


class LlamaCppReview(LlamaCppModel):
    """Request a semantic candidate using the verified local model."""

    def decide(self, predicate: object) -> object:
        """Send the compiled predicate and actual evidence slots."""
        answer, _ = self.complete_json(
            SYSTEM,
            predicate_text(predicate)[0],
            SCHEMA,
            max_tokens=256,
            max_prompt_tokens=8192 - 256,
        )
        return answer

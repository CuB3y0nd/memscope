"""A model-visible tool supplied explicitly by the Target composition root."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from ollama import Tool as ToolDefinition

type ToolStatus = Literal["returned", "failed"]
type ToolObserver = Callable[
    [str, dict[str, object], str | None, ToolStatus], None
]


@dataclass(frozen=True)
class Tool:
    """Pair a model declaration with one executor owned by the application.

    The invocation receives the model's arguments and the remaining answer
    time in seconds. The executor enforces its own argument, isolation, and
    resource limits before returning the exact text to submit to the model.
    """

    definition: ToolDefinition
    invoke: Callable[[dict[str, object], float], str]
    name: str = field(init=False)

    def __post_init__(self) -> None:
        """Require an actual named tool before it can enter the answer loop."""
        function = self.definition.function
        if (
            self.definition.type != "function"
            or function is None
            or not function.name
        ):
            raise ValueError("The tool requires a named function declaration")
        object.__setattr__(self, "name", function.name)

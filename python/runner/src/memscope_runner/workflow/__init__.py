"""One evidence-led workflow for enrolled writes, independent of Target and UI."""

from pathlib import Path
from typing import Protocol

type Row = dict[str, object]


class Stopped(RuntimeError):
    """No valid authority, evidence or budget for the requested next operation."""


class Owner(Protocol):
    """The local supervisor retains all credentials outside guest processes."""

    @property
    def directory(self) -> Path:
        """Directory containing the registered sources for this Journal."""
        ...

    @property
    def database(self) -> str:
        """Private connection granted only to the trusted worker."""
        ...

    @property
    def read_token(self) -> str:
        """Operator credential used to open one narrowly scoped MCP."""
        ...

    @property
    def native_registration(self) -> Path:
        """Optional owner-only store lifecycle registration."""
        ...

    def api(self, route: str, data: Row | None = None) -> Row:
        """Use the same permission-checked reads as the Workbench."""
        ...


def failure_cause(error: BaseException) -> BaseException:
    """Unpack a single task failure without discarding independent failures."""
    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    return error

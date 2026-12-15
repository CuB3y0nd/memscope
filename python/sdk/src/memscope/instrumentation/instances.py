"""Identify and wrap qualified concrete clients instance by instance."""

from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from threading import Lock
from typing import Literal

_MARKER = "_memscope_instrumentation"
# Native instances may be passed to more than one SDK. Serialize attachment
# ownership checks and wrapper installation across their connection workers.
attachment_lock = Lock()
native_memory_call: ContextVar[Callable[[], None] | None] = ContextVar(
    "memscope_native_memory_call", default=None
)


@dataclass(frozen=True, slots=True)
class Placement:
    """Record the observing owner and registered source for one instance."""

    owner: object
    role: Literal["memory", "model"]


def concrete(value: object, module: str, name: str) -> bool:
    """Resolve only the expected library type for an eligible component."""
    cls = type(value)
    return (
        cls.__module__ == module
        and cls.__name__ == name
        and getattr(import_module(module), name, None) is cls
    )


def argument(
    args: tuple[object, ...],
    kwargs: dict[str, object],
    position: int,
    name: str,
) -> object:
    """Read a present original argument without invoking framework defaults."""
    return args[position] if len(args) > position else kwargs.get(name)


def installed(distribution: str, release: str) -> bool:
    """Require the locally qualified release without querying the network."""
    try:
        return version(distribution) == release
    except PackageNotFoundError:
        return False


def placement(component: object) -> Placement | None:
    """Return the registration marker on an eligible native instance."""
    attributes = vars(component)
    marker = attributes.get(_MARKER)
    return marker if type(marker) is Placement else None


def attach(
    component: object, marker: Placement, methods: Mapping[str, object]
) -> None:
    """Install already prepared wrappers on this instance alone."""
    vars(component).update({**methods, _MARKER: marker})

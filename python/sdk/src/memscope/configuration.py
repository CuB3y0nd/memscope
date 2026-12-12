"""Resolve deployment-owned observation sources and credential references."""

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from memscope.capture.evidence.fields import bounded_text

_MAX_CONFIG_BYTES = 32 * 1024
_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]{0,127}")


@dataclass(frozen=True)
class Source:
    """A registered source and its separate write-only grant."""

    id: str
    token: str = field(repr=False)


@dataclass(frozen=True)
class ExecutionSource:
    """Approved materialized fields at observed execution boundaries."""

    source: Source
    capture_input: bool = False
    capture_output: bool = False
    capture_request: bool = False


@dataclass(frozen=True)
class BackendSource:
    """A configured backend alias with a qualified adapter and version."""

    source: Source
    adapter: str
    version: str


@dataclass(frozen=True)
class Connection:
    """The observation configuration assigned to one registered Target."""

    journal_url: str
    target: str
    execution: ExecutionSource | None
    backends: dict[str, BackendSource]

    @classmethod
    def load(cls) -> Connection:
        """Read the selected TOML file and resolve its credential references.

        `MEMSCOPE_CONFIG` selects an explicit file. The application working
        directory provides `memscope-sdk.toml` when the variable is unset.

        Raises:
            OSError: The selected file cannot be read.
            ValueError: Declarations, credentials, or their assignments are invalid.
        """
        selected = os.environ.get("MEMSCOPE_CONFIG")
        path = Path("memscope-sdk.toml" if selected is None else selected)
        with path.open("rb") as stream:
            data = stream.read(_MAX_CONFIG_BYTES + 1)
        if len(data) > _MAX_CONFIG_BYTES:
            raise ValueError("SDK configuration exceeds its size limit")
        raw = _table(
            tomllib.loads(data.decode("utf-8")),
            {"version", "journal_url", "target", "execution", "backends"},
        )
        schema = raw.get("version")
        target = raw.get("target")
        if type(schema) is not int or schema != 1 or not _identifier(target):
            raise ValueError("Invalid SDK configuration version or Target")
        journal_url = _origin(raw.get("journal_url"))
        execution = _execution(raw["execution"]) if "execution" in raw else None
        backends = _backends(raw.get("backends", {}))
        sources = [backend.source for backend in backends.values()]
        if execution is not None:
            sources.append(execution.source)
        if (
            not sources
            or len({source.id for source in sources}) != len(sources)
            or len({source.token for source in sources}) != len(sources)
        ):
            raise ValueError("Sources require distinct identities and grants")
        return cls(journal_url, cast("str", target), execution, backends)


def _table(raw: object, fields: set[str] | None = None) -> dict[str, object]:
    """Validate a materialized declaration against its owned field names."""
    if type(raw) is not dict or (fields is not None and set(raw) - fields):
        raise ValueError("Invalid SDK configuration section")
    return cast("dict[str, object]", raw)


def _identifier(value: object) -> bool:
    """Check a local registration name without inferring backend identity."""
    return type(value) is str and _SOURCE_ID.fullmatch(value) is not None


def _origin(value: object) -> str:
    """Accept an HTTPS origin or a loopback HTTP origin without user info."""
    if not bounded_text(value, 2048):
        raise ValueError("Invalid Journal origin")
    origin = urlsplit(value)
    if (
        origin.scheme not in ("http", "https")
        or origin.hostname is None
        or origin.username is not None
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
        or origin.port == 0
        or (
            origin.scheme == "http"
            and origin.hostname not in ("127.0.0.1", "::1", "localhost")
        )
    ):
        raise ValueError("Use a loopback HTTP or HTTPS Journal origin")
    return value


def _source(table: dict[str, object]) -> Source:
    """Resolve one opaque grant without putting its value in diagnostics."""
    identity, env = table.get("id"), table.get("token_env")
    if (
        not _identifier(identity)
        or type(env) is not str
        or not _ENV_NAME.fullmatch(env)
    ):
        raise ValueError("Invalid capture source or credential reference")
    token = os.environ.get(env)
    if (
        token is None
        or not 24 <= len(token) <= 4096
        or not all("!" <= character <= "~" for character in token)
    ):
        raise ValueError("Capture source credential is unavailable or invalid")
    return Source(cast("str", identity), token)


def _enabled(table: dict[str, object], field_name: str) -> bool:
    """Read an explicit capture permission with a deny-by-default policy."""
    value = table.get(field_name, False)
    if type(value) is not bool:
        raise ValueError("Invalid execution capture policy")
    return value


def _execution(raw: object) -> ExecutionSource:
    """Read the execution source grant and its approved content fields."""
    table = _table(
        raw,
        {
            "id",
            "token_env",
            "capture_input",
            "capture_output",
            "capture_request",
        },
    )
    return ExecutionSource(
        _source(table),
        _enabled(table, "capture_input"),
        _enabled(table, "capture_output"),
        _enabled(table, "capture_request"),
    )


def _backends(raw: object) -> dict[str, BackendSource]:
    """Read explicitly registered backend aliases and adapter versions."""
    tables = _table(raw)
    if len(tables) > 16:
        raise ValueError("Too many backend aliases")
    backends: dict[str, BackendSource] = {}
    for alias, raw_backend in tables.items():
        if not _identifier(alias):
            raise ValueError("Invalid backend alias")
        table = _table(raw_backend, {"id", "token_env", "adapter", "version"})
        adapter, version = table.get("adapter"), table.get("version")
        if not _identifier(adapter) or not bounded_text(version, 128):
            raise ValueError("Invalid adapter name or version")
        backends[alias] = BackendSource(
            _source(table), cast("str", adapter), version
        )
    return backends

"""Resolve the SDK destination and validate approved source grants."""

import os
import re
from dataclasses import dataclass, field
from typing import cast
from urllib.parse import urlsplit

from memscope.capture.evidence.fields import bounded_text, event_id
from memscope.capture.evidence.types import NativeRevision

_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


@dataclass(frozen=True)
class Destination:
    """The fixed origin and bootstrap credential supplied to the SDK."""

    url: str
    token: str = field(repr=False)

    @classmethod
    def resolve(cls, url: str | None, token: str | None) -> Destination:
        """Use explicit arguments or the application environment.

        Raises:
            ValueError: The origin or SDK token is invalid or unavailable.
        """
        origin = (
            os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
            if url is None
            else url
        )
        secret = (
            os.environ.get("MEMSCOPE_SDK_TOKEN") if token is None else token
        )
        return cls(_origin(origin), _token(secret))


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
class RevisionScope:
    """One deployment-qualified native scope, renewed on replacement."""

    native_scope: str
    scope_lifecycle: str

    def revision(self, position: object) -> NativeRevision | None:
        """Preserve a returned integer exactly or omit unsupported evidence."""
        if type(position) is not int or not 0 <= position < 1 << 64:
            return None
        return {
            "native_scope": self.native_scope,
            "scope_lifecycle": self.scope_lifecycle,
            "position": str(position),
        }


@dataclass(frozen=True)
class BackendSource:
    """One backend grant paired with its qualified adapter and version."""

    source: Source
    adapter: str
    version: str
    revision_scope: RevisionScope | None = None


@dataclass(frozen=True)
class Connection:
    """The source-specific grants authorized by the Journal."""

    backend: BackendSource | None
    execution: ExecutionSource | None

    @classmethod
    def from_response(cls, value: object) -> Connection:
        """Reject malformed or duplicate grants before installing observers.

        Raises:
            ValueError: The server supplied an invalid capture contract.
        """
        payload = _record(value, {"backend", "execution"})
        backend = (
            _backend(payload["backend"])
            if payload["backend"] is not None
            else None
        )
        execution = (
            _execution(payload["execution"])
            if payload["execution"] is not None
            else None
        )
        if (backend is None and execution is None) or (
            backend is not None
            and execution is not None
            and (
                backend.source.id == execution.source.id
                or backend.source.token == execution.source.token
            )
        ):
            raise ValueError("Invalid source grants")
        return cls(backend, execution)


def _record(value: object, fields: set[str]) -> dict[str, object]:
    """Require the complete current response shape at each boundary."""
    if type(value) is not dict or set(value) != fields:
        raise ValueError("Invalid SDK connection response")
    return cast("dict[str, object]", value)


def _token(value: object) -> str:
    """Validate an opaque credential without revealing its value."""
    if (
        type(value) is not str
        or not 24 <= len(value) <= 4096
        or not all("!" <= character <= "~" for character in value)
    ):
        raise ValueError("Invalid SDK credential")
    return value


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


def _source(value: object) -> Source:
    """Read one server-issued write grant."""
    table = _record(value, {"id", "ingest_token"})
    source = table["id"]
    if type(source) is not str or _SOURCE_ID.fullmatch(source) is None:
        raise ValueError("Invalid capture source")
    return Source(source, _token(table["ingest_token"]))


def _execution(value: object) -> ExecutionSource:
    """Read the execution grant and the independently approved field policy."""
    table = _record(value, {"source", "capture"})
    policy = _record(table["capture"], {"input", "output", "request"})
    capture_input, capture_output, capture_request = (
        policy["input"],
        policy["output"],
        policy["request"],
    )
    if (
        type(capture_input) is not bool
        or type(capture_output) is not bool
        or type(capture_request) is not bool
    ):
        raise ValueError("Invalid execution capture policy")
    return ExecutionSource(
        _source(table["source"]), capture_input, capture_output, capture_request
    )


def _backend(value: object) -> BackendSource:
    """Read a qualified backend without trusting client-supplied identity."""
    fields = {"source", "adapter", "version"}
    scope = None
    if type(value) is dict and "revision_scope" in value:
        fields.add("revision_scope")
        registered = _record(
            value["revision_scope"], {"native_scope", "scope_lifecycle"}
        )
        collection = registered["native_scope"]
        lifecycle = registered["scope_lifecycle"]
        if not bounded_text(collection, 128) or not event_id(lifecycle):
            raise ValueError("Invalid native revision registration")
        scope = RevisionScope(collection, lifecycle)
    table = _record(value, fields)
    adapter, version = table["adapter"], table["version"]
    if (
        type(adapter) is not str
        or _SOURCE_ID.fullmatch(adapter) is None
        or not bounded_text(version, 128)
    ):
        raise ValueError("Invalid adapter qualification")
    return BackendSource(_source(table["source"]), adapter, version, scope)

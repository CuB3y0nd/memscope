"""Load the deployment's credentials and qualified observation boundaries."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from memscope.capture.collector import Collector
from memscope.capture.evidence.authentication import authority_identifier
from memscope.delivery import http_delivery

_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_OBSERVATIONS = frozenset({"extract", "write", "recall", "delete"})


@dataclass(frozen=True)
class CaptureSource:
    """Stable source identity and its deployment-issued ingest credential."""

    id: str
    ingest_token: str = field(repr=False)


@dataclass(frozen=True)
class BackendProfile:
    """Observation boundaries qualified for a specific adapter configuration.

    The profile describes deployment capability. Evidence available for an
    individual operation still depends on what the adapter actually captured.
    """

    adapter: str
    version: str
    configuration: dict[str, str]
    observations: tuple[str, ...]


@dataclass(frozen=True)
class AuthenticationAuthority:
    """Deployment grant for one authentication boundary of an Execution Hook.

    This describes what the Journal will admit. The application still obtains
    each caller's identity from its own authenticated entry.
    """

    issuer: str
    method: str


@dataclass(frozen=True)
class CaptureConfig:
    """Connect both roles to a Journal using one deployment-owned file."""

    journal_url: str
    backend: CaptureSource
    execution: CaptureSource
    backend_profile: BackendProfile | None = None
    execution_authentication: AuthenticationAuthority | None = None

    @classmethod
    def load(cls, path: Path | None = None) -> CaptureConfig:
        """Read and validate the connection before starting either worker.

        Args:
            path: Trusted JSON file supplied by the deployment. Defaults to
                memscope-capture.json in the working directory. Keep the file
                readable only by the service processes that use its grants.

        Returns:
            The connection settings and optional deployment qualifications.

        Raises:
            OSError: The deployment file cannot be read.
            ValueError: The file contains invalid or conflicting settings.
        """
        if path is None:
            path = Path("memscope-capture.json")
        raw: object = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or set(raw) - {
            "journal_url",
            "backend",
            "execution",
            "backend_profile",
            "execution_authentication",
        }:
            raise ValueError("Invalid capture configuration")
        url = raw.get("journal_url")
        if not isinstance(url, str):
            raise ValueError(
                "Provide a Journal origin in capture configuration"
            )
        origin = urlsplit(url)
        if (
            origin.scheme not in ("http", "https")
            or origin.hostname is None
            or origin.username is not None
            or origin.path not in ("", "/")
            or origin.query
            or origin.fragment
            or (
                origin.scheme == "http"
                and origin.hostname not in ("127.0.0.1", "::1", "localhost")
            )
        ):
            raise ValueError("Use a loopback HTTP or HTTPS Journal origin")
        backend = _source(raw.get("backend"))
        execution = _source(raw.get("execution"))
        if (
            backend.id == execution.id
            or backend.ingest_token == execution.ingest_token
        ):
            raise ValueError(
                "Capture roles require separate identities and credentials"
            )
        profile = raw.get("backend_profile")
        authority = raw.get("execution_authentication")
        return cls(
            url,
            backend,
            execution,
            _profile(profile) if profile is not None else None,
            _authority(authority) if authority is not None else None,
        )

    def connect(self) -> tuple[Collector, Collector]:
        """Open independent backend and execution queues in that order.

        Call in each process that captures observations, after any fork.
        Close both queues after the application stops producing observations.
        Connection settings are used only by the background delivery workers.
        """
        return (
            Collector(
                http_delivery(self.journal_url, self.backend.ingest_token)
            ),
            Collector(
                http_delivery(self.journal_url, self.execution.ingest_token)
            ),
        )


def _source(raw: object) -> CaptureSource:
    """Check one source identity and grant without including secrets in errors."""
    if isinstance(raw, dict) and set(raw) == {"id", "ingest_token"}:
        identity, token = raw["id"], raw["ingest_token"]
        if (
            isinstance(identity, str)
            and _SOURCE_ID.fullmatch(identity)
            and isinstance(token, str)
            and len(token) >= 24
            and all("!" <= character <= "~" for character in token)
        ):
            return CaptureSource(identity, token)
    raise ValueError("Invalid capture source")


def _authority(raw: object) -> AuthenticationAuthority:
    """Validate the deployment's bounded, credential-free authority metadata."""
    if isinstance(raw, dict) and set(raw) == {"issuer", "method"}:
        issuer, method = raw["issuer"], raw["method"]
        if authority_identifier(issuer) and authority_identifier(method):
            return AuthenticationAuthority(issuer, method)
    raise ValueError("Invalid execution authentication authority")


def _profile(raw: object) -> BackendProfile:
    """Read a bounded deployment profile describing known observation kinds."""
    if isinstance(raw, dict) and set(raw) == {
        "adapter",
        "version",
        "configuration",
        "observations",
    }:
        adapter, version = raw["adapter"], raw["version"]
        configuration, observations = raw["configuration"], raw["observations"]
        if (
            _profile_text(adapter)
            and _profile_text(version)
            and isinstance(configuration, dict)
            and len(configuration) <= 16
            and all(
                _profile_text(key) and _profile_text(value)
                for key, value in configuration.items()
            )
            and isinstance(observations, list)
            and 0 < len(observations) <= len(_OBSERVATIONS)
            and all(
                isinstance(item, str) and item in _OBSERVATIONS
                for item in observations
            )
            and len(set(observations)) == len(observations)
        ):
            return BackendProfile(
                adapter, version, configuration, tuple(observations)
            )
    raise ValueError("Invalid backend observation profile")


def _profile_text(value: object) -> bool:
    """Bound printable adapter metadata without accepting whitespace."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and all("!" <= character <= "~" for character in value)
    )

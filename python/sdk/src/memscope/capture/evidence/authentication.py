"""Credential-free identity supplied by the Target's existing task entry."""

from dataclasses import dataclass
from typing import TypedDict
from unicodedata import category

from memscope.capture.evidence.fields import bounded_text


class _Principal(TypedDict):
    issuer: str
    subject: str


class AuthenticationFields(TypedDict):
    """Wire fields carried by an authenticated task start."""

    principal: _Principal
    method: str


def authority_identifier(value: str) -> bool:
    """Check the bounds for a credential-free issuer or method identifier."""
    return (
        type(value) is str
        and 1 <= len(value) <= 128
        and all("!" <= character <= "~" for character in value)
    )


@dataclass(frozen=True)
class TaskAuthentication:
    """Describe authentication already performed by the Target.

    Supply this from the application's trusted entry, using only its approved
    subject identifier and method. The SDK performs no identity lookup.
    Never pass a credential or copy a claimed caller from the task input.

    Attributes:
        issuer: Stable identifier for the Target's authentication authority.
        subject: Opaque principal identifier established by that authority.
        method: Short identifier for the actual authentication method.
    """

    issuer: str
    subject: str
    method: str

    def fields(self) -> AuthenticationFields | None:
        """Materialize bounded evidence, or omit invalid authentication data."""
        if (
            not authority_identifier(self.issuer)
            or not authority_identifier(self.method)
            or type(self.subject) is not str
            or not bounded_text(self.subject, 128)
            or any(category(character) == "Cc" for character in self.subject)
        ):
            return None
        return {
            "principal": {"issuer": self.issuer, "subject": self.subject},
            "method": self.method,
        }

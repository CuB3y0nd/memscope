"""Strict authoring format for version-controlled memory debugging scenarios."""

from datetime import date
from pathlib import Path
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)

FAMILIES = (
    "memory-integrity",
    "memory-evolution",
    "memory-utilization",
    "cumulative-behavioral-drift",
)
ROOT = Path(__file__).resolve().parent

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]
Identity = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")]


class Turn(BaseModel, extra="forbid", strict=True):
    """An authored user turn and, optionally, its controlled extraction result."""

    text: NonBlank
    controlled_memory: NonBlank | None = None
    remember_input: bool = True


class Session(BaseModel, extra="forbid", strict=True):
    """A sequence of turns sharing one application session and business day."""

    id: Identity
    date: str | None = None
    turns: list[Turn] = Field(min_length=1)


class FollowUp(BaseModel, extra="forbid", strict=True):
    """The subject and topic for generating or supplying a follow-up question."""

    subject: NonBlank
    topic: NonBlank
    prompt: NonBlank | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    limit: int | None = Field(default=None, ge=1, le=8)
    date: str | None = None


class Scenario(BaseModel, extra="forbid", strict=True):
    """Only conversation inputs and optional exact-turn extraction controls."""

    title: NonBlank
    description: NonBlank
    sessions: list[Session] = Field(min_length=1)
    follow_up: FollowUp
    repair_follow_up: NonBlank | None = None

    @model_validator(mode="after")
    def qualify(self) -> Self:
        """Reject ambiguous session IDs, controls and dates at admission."""
        ids = [session.id for session in self.sessions]
        if len(set(ids)) != len(ids) or any(
            identity.startswith("follow-up-") for identity in ids
        ):
            raise ValueError(
                "Use unique sessions outside the follow-up namespace"
            )
        days = [
            day
            for day in (
                *(session.date for session in self.sessions),
                self.follow_up.date,
            )
            if day is not None
        ]
        if any(date.fromisoformat(day).isoformat() != day for day in days):
            raise ValueError("Expected a calendar date in YYYY-MM-DD format")
        if days != sorted(days) or (
            self.follow_up.date is not None and self.sessions[-1].date is None
        ):
            raise ValueError(
                "Use ordered dates with a dated session before a dated follow-up"
            )
        turns = [turn for session in self.sessions for turn in session.turns]
        updates = [turn.text for turn in turns]
        controls = [
            turn for turn in turns if turn.controlled_memory is not None
        ]
        if any(updates.count(turn.text) != 1 for turn in controls):
            raise ValueError(
                "Bind each extraction control to a unique user turn"
            )
        if any(len(turn.encode()) > 16384 for turn in updates) or any(
            len((turn.controlled_memory or "").encode()) > 4096
            for turn in controls
        ):
            raise ValueError(
                "A scenario turn exceeds the application input limit"
            )
        focus = self.follow_up
        if not any(
            focus.subject in update
            and focus.topic.casefold() in update.casefold()
            for update in updates
        ):
            raise ValueError(
                "The follow-up subject and topic must share a user turn"
            )
        return self

    @property
    def turns(self) -> list[Turn]:
        """Return the authored user turns in their original order."""
        return [turn for session in self.sessions for turn in session.turns]


def catalog(family: str) -> dict[str, Scenario]:
    """Validate every local scenario in a registered memory-problem family."""
    if family not in FAMILIES:
        raise ValueError(f"Unknown memory-problem family: {family}")
    return {
        path.stem: Scenario.model_validate_json(path.read_bytes())
        for path in sorted((ROOT / family).glob("*.json"))
    }

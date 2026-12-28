"""Reuse validated independent judgments for identical approved predicates."""

import json
from hashlib import sha256
from pathlib import Path

from memscope_runner.fields import record, text
from memscope_runner.worker import read, save_private
from memscope_runner.workflow import Row


class ReviewCache:
    """Store immutable decisions behind a full review scope and evidence digest."""

    def __init__(self, root: Path, scope: Row) -> None:
        """Bind one owner-only cache directory to its model and review protocol."""
        self.directory = root / "review-cache"
        self.scope = scope

    def _path(self, request: Row) -> Path:
        encoded = json.dumps(
            {"scope": self.scope, "request": request},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return self.directory / f"{sha256(encoded).hexdigest()}.json"

    def get(self, request: Row) -> Row | None:
        """Return a matching prior decision, rejecting scope or content drift."""
        path = self._path(request)
        if not path.is_file():
            return None
        cached = read(path)
        if cached["scope"] != self.scope or cached["request"] != request:
            raise ValueError(
                "Review cache identity does not match its evidence"
            )
        decision = record(cached["decision"])
        if (
            decision.get("holds") not in (True, False, None)
            or not text(decision["basis"]).strip()
            or not isinstance(decision.get("witnesses"), list)
        ):
            raise ValueError("Review cache contains an invalid decision")
        return decision

    def put(self, request: Row, decision: Row) -> None:
        """Persist one validated decision without replacing a conflicting receipt."""
        path = self._path(request)
        if path.exists():
            if self.get(request) != decision:
                raise ValueError(
                    "Review cache already contains a different decision"
                )
            return
        self.directory.mkdir(exist_ok=True, mode=0o700)
        save_private(
            path,
            {"scope": self.scope, "request": request, "decision": decision},
        )

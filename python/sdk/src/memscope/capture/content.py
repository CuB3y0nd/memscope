"""Freeze bounded content and frame it for asynchronous Journal delivery."""

import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import cast

CHUNK_BYTES = 8192
_TEXT_WINDOW = CHUNK_BYTES // 4


def _windows(text: str) -> Iterator[str]:
    """Read immutable text in small windows, including non-ASCII characters."""
    for start in range(0, len(text), _TEXT_WINDOW):
        yield text[start : start + _TEXT_WINDOW]


def _json_string(text: str) -> Iterator[str]:
    """Use standard JSON escaping without materializing one large escaped value."""
    yield '"'
    for window in _windows(text):
        yield json.dumps(window, ensure_ascii=False)[1:-1]
    yield '"'


def _json_tokens(value: object) -> Iterator[str]:
    """Serialize plain JSON values without calling application-defined conversions."""
    if type(value) is str:
        yield from _json_string(value)
    elif type(value) is dict:
        yield "{"
        for index, (key, child) in enumerate(
            cast("dict[object, object]", value).items()
        ):
            if type(key) is not str:
                raise ValueError("Expected a string JSON field name")
            if index:
                yield ","
            yield from _json_string(key)
            yield ":"
            yield from _json_tokens(child)
        yield "}"
    elif type(value) in (list, tuple):
        yield "["
        for index, child in enumerate(cast("Iterable[object]", value)):
            if index:
                yield ","
            yield from _json_tokens(child)
        yield "]"
    elif value is None or type(value) in (bool, int, float):
        yield json.dumps(value, allow_nan=False)
    else:
        raise TypeError("Expected a materialized JSON value")


def _utf8_boundary(data: bytes, end: int) -> int:
    """Move a byte index back to a character boundary if it splits a character."""
    while end < len(data) and data[end] & 0xC0 == 0x80:
        end -= 1
    return end


@dataclass(frozen=True)
class FrozenContent:
    """UTF-8 bytes captured at a boundary and whether the source text ended."""

    body: bytes
    complete: bool

    @classmethod
    def text(cls, value: str, budget: int) -> FrozenContent:
        """Keep the observed text up to the shared capture budget."""
        return cls._freeze(_windows(value), budget)

    @classmethod
    def structured(cls, value: dict[str, object], budget: int) -> FrozenContent:
        """Freeze materialized JSON without deferring access to mutable values."""
        if type(value) is not dict:
            raise TypeError("Expected a task output object")
        return cls._freeze(_json_tokens(value), budget)

    @classmethod
    def _freeze(cls, pieces: Iterable[str], budget: int) -> FrozenContent:
        """Stop walking the source as soon as the byte allowance is exhausted."""
        buffer = bytearray()
        for piece in pieces:
            encoded = piece.encode()
            remaining = budget - len(buffer)
            if len(encoded) > remaining:
                buffer.extend(encoded[: _utf8_boundary(encoded, remaining)])
                return cls(bytes(buffer), False)
            buffer.extend(encoded)
        return cls(bytes(buffer), True)

    def _chunk_ranges(self) -> Iterator[tuple[int, int]]:
        """Walk byte ranges without splitting a character."""
        start = 0
        while start < len(self.body):
            end = _utf8_boundary(
                self.body, min(start + CHUNK_BYTES, len(self.body))
            )
            yield start, end
            start = end

    def manifest(self, event_id: str, field: str) -> dict[str, object]:
        """Bind the captured bytes and sequence length to an observation field."""
        return {
            "kind": "manifest",
            "event_id": event_id,
            "field": field,
            "byte_length": str(len(self.body)),
            "chunks": sum(1 for _ in self._chunk_ranges()),
            "sha256": hashlib.sha256(self.body).hexdigest(),
            "complete": self.complete,
        }

    def packets(self, event_id: str, field: str) -> Iterator[bytes]:
        """Encode one chunk per batch so framing stays below the existing limit."""
        for index, (start, end) in enumerate(self._chunk_ranges()):
            text = self.body[start:end].decode()
            yield json.dumps(
                {
                    "schema_version": 1,
                    "events": [],
                    "contents": [
                        {
                            "kind": "chunk",
                            "event_id": event_id,
                            "field": field,
                            "index": index,
                            "text": text,
                        }
                    ],
                },
                ensure_ascii=False,
            ).encode()

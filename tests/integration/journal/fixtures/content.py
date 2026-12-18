"""Manifest and packet fixtures shared by observation and check probes."""

import hashlib

from transport.http import WireObject


def attachment(
    event_id: str, field: str, text: str, *, complete: bool = True
) -> tuple[WireObject, list[WireObject]]:
    """Prepare stable manifest and chunk packets with multibyte boundaries."""
    body = text.encode()
    chunks = [
        {
            "kind": "chunk",
            "event_id": event_id,
            "field": field,
            "index": i,
            "text": text[start : start + 2000],
        }
        for i, start in enumerate(range(0, len(text), 2000))
    ]
    manifest = {
        "kind": "manifest",
        "event_id": event_id,
        "field": field,
        "byte_length": str(len(body)),
        "chunks": len(chunks),
        "sha256": hashlib.sha256(body).hexdigest(),
        "complete": complete,
    }
    return manifest, chunks

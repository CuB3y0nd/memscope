"""Configure the actual instrumentation SDK against disposable Journal grants."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from transport.http import (
    BASE_URL,
    CAPTURE,
    WireObject,
)


@contextmanager
def sdk_configuration(
    directory: Path, url: str = BASE_URL, *, capture: WireObject | None = None
) -> Iterator[None]:
    """Provide the test SDK's authorized fields and the selected source grants."""
    grants = CAPTURE if capture is None else capture
    path = directory / "memscope-sdk.toml"
    path.write_text(
        "\n".join(
            (
                "version = 1",
                f"journal_url = {json.dumps(url)}",
                'target = "integration-target"',
                "[execution]",
                f"id = {json.dumps(grants['execution']['id'])}",
                'token_env = "TEST_EXECUTION_TOKEN"',
                "capture_input = true",
                "capture_output = true",
                "capture_request = true",
                "[backends.primary]",
                f"id = {json.dumps(grants['backend']['id'])}",
                'token_env = "TEST_BACKEND_TOKEN"',
                'adapter = "mem0"',
                'version = "2.2.1"',
            )
        ),
        encoding="utf-8",
    )
    with patch.dict(
        os.environ,
        MEMSCOPE_CONFIG=str(path),
        TEST_EXECUTION_TOKEN=grants["execution"]["ingest_token"],
        TEST_BACKEND_TOKEN=grants["backend"]["ingest_token"],
    ):
        yield

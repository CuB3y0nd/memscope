"""Configure the actual instrumentation SDK against disposable Journal grants."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    SOURCE_ID,
)


@contextmanager
def sdk_configuration(directory: Path, url: str = BASE_URL) -> Iterator[None]:
    """Provide an isolated SDK configuration with explicitly authorized fields."""
    path = directory / "memscope-sdk.toml"
    path.write_text(
        "\n".join(
            (
                "version = 1",
                f"journal_url = {json.dumps(url)}",
                'target = "integration-target"',
                "[execution]",
                f"id = {json.dumps(EXECUTION_SOURCE)}",
                'token_env = "TEST_EXECUTION_TOKEN"',
                "capture_input = true",
                "capture_output = true",
                "capture_request = true",
                "[backends.primary]",
                f"id = {json.dumps(SOURCE_ID)}",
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
        TEST_EXECUTION_TOKEN=EXECUTION_TOKEN,
        TEST_BACKEND_TOKEN=INGEST_TOKEN,
    ):
        yield

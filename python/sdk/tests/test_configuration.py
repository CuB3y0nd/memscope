"""Verify a single deployment file keeps the capture roles separate."""

import json
import os
import tempfile
import unittest
from collections.abc import Callable
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from memscope import CaptureConfig, TaskCapture


class CaptureConfigurationTests(unittest.TestCase):
    """Exercise the SDK startup interface with deployment-owned configuration."""

    def test_loads_one_file_and_uses_two_distinct_grants(self) -> None:
        """Send writes and task evidence through their respective credentials."""
        delivered: dict[str, list[str]] = {}
        backend_token = "A" * 32
        execution_token = "B" * 32

        def receive(url: str, token: str) -> Callable[[bytes], bool]:
            self.assertEqual(url, "http://127.0.0.1:5700")

            def send(batch: bytes) -> bool:
                [event] = json.loads(batch)["events"]
                delivered.setdefault(token, []).append(event["payload"]["kind"])
                return True

            return send

        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "memscope-capture.json"
            path.write_text(
                json.dumps(
                    {
                        "journal_url": "http://127.0.0.1:5700",
                        "backend": {
                            "id": "memory",
                            "ingest_token": backend_token,
                        },
                        "execution": {
                            "id": "agent",
                            "ingest_token": execution_token,
                        },
                    }
                ),
                encoding="utf-8",
            )
            with chdir(scratch), patch.dict(os.environ, clear=True):
                config = CaptureConfig.load()
            with patch.dict(os.environ, {"MEMSCOPE_CAPTURE_CONFIG": str(path)}):
                self.assertEqual(CaptureConfig.load(), config)
        self.assertEqual(
            (config.backend.id, config.execution.id), ("memory", "agent")
        )
        self.assertNotIn(backend_token, repr(config))
        with patch("memscope.configuration.http_delivery", side_effect=receive):
            backend, execution = config.connect()
            try:
                self.assertTrue(backend.record_write("note", "Remembered text"))
                self.assertTrue(
                    TaskCapture(execution, "session").record_start("Question")
                )
            finally:
                self.assertTrue(backend.close())
                self.assertTrue(execution.close())
        self.assertEqual(
            delivered,
            {backend_token: ["mutation"], execution_token: ["task_started"]},
        )

    def test_rejects_shared_credentials_and_insecure_remote_urls(self) -> None:
        """Fail before starting workers if the roles or destination are invalid."""
        capture = {
            "journal_url": "http://127.0.0.1:5700",
            "backend": {"id": "memory", "ingest_token": "A" * 32},
            "execution": {"id": "agent", "ingest_token": "B" * 32},
        }
        cases = (
            (
                {"execution": {"id": "agent", "ingest_token": "A" * 32}},
                "separate",
            ),
            ({"journal_url": "http://collector.example"}, "loopback"),
        )
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "capture.json"
            for override, error in cases:
                with (
                    self.subTest(error=error),
                    self.assertRaisesRegex(ValueError, error),
                ):
                    path.write_text(
                        json.dumps(capture | override), encoding="utf-8"
                    )
                    CaptureConfig.load(path)

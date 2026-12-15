"""Retain capture failures independently of the application outcome."""

from pathlib import Path

from pytest import LogCaptureFixture
from run import _save_completion


def test_unavailable_capture_output_leaves_the_original_file_and_exit(
    tmp_path: Path, caplog: LogCaptureFixture
) -> None:
    """An exclusive-create collision cannot override the completed task."""
    output = tmp_path / "capture.json"
    output.write_text("previous owner evidence", encoding="utf-8")
    _save_completion(output, {})
    assert output.read_text(encoding="utf-8") == "previous owner evidence"
    assert "Could not retain the final capture report" in caplog.text

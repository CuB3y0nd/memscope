"""Capture memory evidence without adding native calls."""

from memscope.capture.collector import Collector
from memscope.capture.evidence import (
    CapturedText,
    ExtractionInputs,
    OperationStatus,
    RecallHit,
    RecallSlot,
    capture_text,
)
from memscope.capture.task import TaskCapture, TaskOutcome
from memscope.delivery import http_delivery

__all__ = [
    "CapturedText",
    "Collector",
    "ExtractionInputs",
    "OperationStatus",
    "RecallHit",
    "RecallSlot",
    "TaskCapture",
    "TaskOutcome",
    "capture_text",
    "http_delivery",
]

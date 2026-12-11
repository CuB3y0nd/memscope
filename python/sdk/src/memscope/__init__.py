"""Capture memory evidence without adding native calls."""

from memscope.capture.collector import Collector
from memscope.capture.completion import ProducerCompletion
from memscope.capture.evidence.authentication import TaskAuthentication
from memscope.capture.evidence.types import (
    CapturedText,
    ExtractionInputs,
    NativeWrite,
    OperationStatus,
    PreviousWrite,
    RecallHit,
    RecallSlot,
    capture_text,
)
from memscope.capture.task import TaskCapture, TaskOutcome
from memscope.configuration import (
    AuthenticationAuthority,
    BackendProfile,
    CaptureConfig,
    CaptureSource,
)
from memscope.delivery import http_delivery

__all__ = [
    "AuthenticationAuthority",
    "BackendProfile",
    "CaptureConfig",
    "CaptureSource",
    "CapturedText",
    "Collector",
    "ExtractionInputs",
    "NativeWrite",
    "OperationStatus",
    "PreviousWrite",
    "ProducerCompletion",
    "RecallHit",
    "RecallSlot",
    "TaskAuthentication",
    "TaskCapture",
    "TaskOutcome",
    "capture_text",
    "http_delivery",
]

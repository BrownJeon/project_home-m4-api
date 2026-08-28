"""task-002 HIGH-1 — Regression test for finetune_max_runtime_seconds value."""
import pytest

from app.config import get_settings


def test_finetune_max_runtime_seconds_is_21600():
    """HIGH-1: Verify FINETUNE_MAX_RUNTIME_SECONDS is 21600 (6 hours).

    This is a regression test to prevent silent value changes.
    Leader decision: 7200 (2h) → 21600 (6h) to avoid false-positive SIGTERM
    on qwen2.5:14b LoRA training.
    """
    settings = get_settings()
    assert (
        settings.finetune_max_runtime_seconds == 21600
    ), f"Expected 21600, got {settings.finetune_max_runtime_seconds}"

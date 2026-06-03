"""Confirmation poll — wait for Twin to reflect the intent's postcondition."""

from __future__ import annotations

from src.napi.confirm.twin_poll import (
    ConfirmationOutcome,
    ConfirmationResult,
    confirm,
)

__all__ = ["ConfirmationOutcome", "ConfirmationResult", "confirm"]

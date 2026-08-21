"""Tiered numeric validator."""

from __future__ import annotations

from src.agents._base.response_validator import validate


def test_observed_numbers_pass() -> None:
    result = [{"answer": 42, "ratio": 0.5}]
    report = validate("The answer is 42 with ratio 0.5.", result)
    assert report.ok is True
    assert report.hard_failures == []


def test_hard_fail_on_synthesized_number() -> None:
    """Number 99 is now inside the trivial-integer range (0-100) per the
    2026-06-09 audit fix (percentage ceilings were false-positive'ing).
    Test uses 12345 so the check exercises the real trace-to-tool-result
    path rather than the trivial-linguistic bypass."""
    result = [{"answer": 42}]
    report = validate("Result is 12345.", result)
    assert report.ok is False
    assert 12345.0 in report.hard_failures


def test_small_integers_in_trivial_range_pass() -> None:
    """Numbers 0..30 are linguistic trivia (years, list indices) and don't
    need to trace to a tool result."""
    report = validate("Step 3 of 5 completed.", [])
    assert report.ok is True


def test_soft_warning_on_paraphrase() -> None:
    result = [{"ratio": 0.67}]
    report = validate("About two-thirds (0.67) are affected.", result)
    assert report.ok is True
    assert "two-thirds" in report.soft_warnings


def test_close_enough_rounding_passes() -> None:
    result = [{"avail": 99.9123}]
    report = validate("Availability is 99.91%.", result)
    assert report.ok is True


def test_thousands_separator_recognised() -> None:
    result = [{"count": 12345}]
    report = validate("Total: 12,345 services.", result)
    assert report.ok is True

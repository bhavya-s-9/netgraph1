"""Tiered numeric validator.

Round-5 acceptance:
  Hard tier — every concrete number in the final Markdown must trace to a
              tool-result value (or input). Synthesized-from-nowhere numbers
              are rejected; the agent must retry or abstain.
  Soft tier — paraphrased numbers ("about two-thirds" for 67%) are logged
              and allowed. Without this the agent retry-loops on rounding.

Audit-round-3 fixes:
  #9  — only NUMERIC values in tool results count as observed numbers. The
        previous walk crawled into strings (timestamps, link IDs, hashes),
        which let any digit-coincidence pass. Strings are now skipped.
  #10 — relative tolerance tightened from 1% to 0.1%. A price of €11 880
        is NOT close-enough to €12 000 for customer-facing quotes.
  #11 — number regex rejects digits inside hostnames (`PAR-PE_VPN-03` no
        longer extracts `03`). Lookbehind excludes `letter-hyphen`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z]-)"           # not preceded by letter-then-hyphen (hostname digit)
    r"(?<![A-Za-z_\d])"         # not preceded by alphanumeric (identifier digit)
    r"-?\d+(?:[,_]\d{3})*(?:\.\d+)?"
    r"(?![A-Za-z_])"
)

# Strip code spans (`...`) and fenced code blocks (```...```) before scanning
# for numbers. Numbers embedded in identifiers rendered as code — link IDs,
# hostnames, URL query strings — are NOT numeric claims the agent must justify.
# Without this the validator false-positives on things like
# `PAR-P-04--PAR-PE_VPN-01--metro--00705` (the `00705` gets parsed as 705.0).
_CODE_SPAN_RE = re.compile(
    r"```[\s\S]*?```"     # fenced blocks (multi-line)
    r"|`[^`]*`",          # inline code spans
)


def _strip_code(text: str) -> str:
    return _CODE_SPAN_RE.sub(" ", text)

_PARAPHRASE_TOKENS = {
    "half", "third", "quarter", "two-thirds", "three-quarters",
    "majority", "minority", "most", "few", "many", "several",
    "around", "approximately", "roughly", "about",
}

DEFAULT_RELATIVE_TOLERANCE = 0.001   # 0.1% — tight for customer-facing quotes
DEFAULT_ABSOLUTE_TOLERANCE = 1e-6


@dataclass
class ValidationReport:
    ok: bool
    hard_failures: list[float] = field(default_factory=list)
    soft_warnings: list[str] = field(default_factory=list)
    observed_numbers: list[float] = field(default_factory=list)
    explanation: str = ""


def _to_float(token: str) -> float | None:
    cleaned = token.replace(",", "").replace("_", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _walk_numbers(obj: Any, sink: set[float]) -> None:
    """Audit #9: collect only NUMERIC values from tool results. Strings are
    NOT mined for embedded digits — timestamps, hashes, hostnames, IDs all
    contain digit-strings that shouldn't license arbitrary numbers in the
    final response.
    """
    if isinstance(obj, bool):
        return
    if isinstance(obj, int | float):
        sink.add(float(obj))
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _walk_numbers(v, sink)
        return
    if isinstance(obj, list | tuple | set | frozenset):
        for v in obj:
            _walk_numbers(v, sink)


def collect_observed_numbers(tool_results: list[dict[str, Any]]) -> set[float]:
    out: set[float] = set()
    for r in tool_results:
        _walk_numbers(r, out)
    return out


def _close_enough(
    value: float,
    observed: set[float],
    *,
    rel_tol: float = DEFAULT_RELATIVE_TOLERANCE,
    abs_tol: float = DEFAULT_ABSOLUTE_TOLERANCE,
) -> bool:
    """Audit #10: 0.1% relative tolerance — €11 880 is NOT close-enough to
    €12 000 for a quote line."""
    for o in observed:
        if o == value:
            return True
        diff = abs(value - o)
        if diff <= abs_tol:
            return True
        if o != 0 and diff / abs(o) <= rel_tol:
            return True
    return False


def validate(
    markdown: str,
    tool_results: list[dict[str, Any]],
    *,
    inputs: dict[str, Any] | None = None,
    rel_tol: float = DEFAULT_RELATIVE_TOLERANCE,
) -> ValidationReport:
    """Tiered check. Returns ok=False on hard failures; ok=True with warnings
    on soft cases."""
    observed = collect_observed_numbers(tool_results)
    if inputs is not None:
        _walk_numbers(inputs, observed)
    # Trivially small numbers: hop counts, list indices, and common percentage
    # constants ("95% global link ceiling", "20% class budget"). Widened from
    # 0..30 to 0..100 so the agent can teach operators about built-in caps
    # without every explanation blowing up the validator. Years are 4-digit so
    # they still need to trace to a tool result.
    trivial = {float(i) for i in range(-10, 101)}

    report = ValidationReport(ok=True, observed_numbers=sorted(observed))
    scannable = _strip_code(markdown)
    for token in _NUMBER_RE.findall(scannable):
        v = _to_float(token)
        if v is None:
            continue
        if v in trivial:
            continue
        if _close_enough(v, observed, rel_tol=rel_tol):
            continue
        report.hard_failures.append(v)

    # Paraphrase warnings.
    md_lower = markdown.lower()
    for token in _PARAPHRASE_TOKENS:
        if token in md_lower:
            report.soft_warnings.append(token)

    if report.hard_failures:
        report.ok = False
        report.explanation = (
            f"{len(report.hard_failures)} number(s) in the response not present "
            "in any tool result: " + ", ".join(str(n) for n in report.hard_failures)
        )
    elif report.soft_warnings:
        report.explanation = (
            "paraphrased quantities present (allowed): "
            + ", ".join(report.soft_warnings)
        )
    else:
        report.explanation = "all numbers trace to tool results"
    return report

"""D7 fold-in (2026-06-01): NetoAI-shape Markdown response validator.

The NetoAI demo's responses follow a strict shape per side chat A's
prompt edits in `prompts/{planning,customer_ops,troubleshooting}/v1.md`:

  1. One or more per-section drill-down headers (Path 1, Customer 1,
     Hypothesis 1, …).
  2. A "Key Observations" or "Key Findings" section.
  3. A "Recommendations" or "Short-Term Actions" section.
  4. A closing "Final Verdict" or "Conclusion" section.

This module enforces 2 + 4 strictly (the demo always shows these blocks
in every response). 1 + 3 are encouraged but not strictly required: a
top-N path response may inline its findings; a one-customer impact
response may collapse drill-down + observations.

Validator returns a `MarkdownReport` carrying every passed / failed
check. The orchestrator can decide what to do (re-prompt, escalate,
strip the response). Default behaviour for the Iter 6 agents:
fail-soft — log + tag the response, do not block.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Required: at least one heading matching one of these labels.
REQUIRED_FINAL_VERDICT = (
    re.compile(r"^\s*#{1,6}\s*final\s+verdict\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*#{1,6}\s*conclusion\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\*{0,2}final\s+verdict\b", re.IGNORECASE | re.MULTILINE),
)

REQUIRED_KEY_FINDINGS = (
    re.compile(r"^\s*#{1,6}\s*key\s+(observations|findings)\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\*{0,2}key\s+(observations|findings)\b", re.IGNORECASE | re.MULTILINE),
)

# Soft: drill-down (any of "Path N", "Customer N", "Hypothesis N", "Scenario N").
SOFT_DRILLDOWN = re.compile(
    r"^\s*#{0,6}\s*(path|customer|hypothesis|scenario|service)\s+\d+",
    re.IGNORECASE | re.MULTILINE,
)

# Soft: recommendations / short-term actions.
SOFT_RECOMMENDATIONS = (
    re.compile(r"^\s*#{1,6}\s*recommendations?\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*#{1,6}\s*short[- ]term\s+actions?\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*#{1,6}\s*next\s+steps?\b", re.IGNORECASE | re.MULTILINE),
)


@dataclass(slots=True)
class MarkdownReport:
    """Per-section pass/fail for one validated response."""

    has_final_verdict: bool = False
    has_key_findings: bool = False
    has_drilldown: bool = False
    has_recommendations: bool = False
    issues: list[str] = field(default_factory=list)

    @property
    def passes_strict(self) -> bool:
        """Strict pass: hard-required sections only (Final Verdict + Key Findings)."""
        return self.has_final_verdict and self.has_key_findings

    @property
    def passes_full(self) -> bool:
        """Full pass: every demo-shape section present."""
        return (
            self.has_final_verdict
            and self.has_key_findings
            and self.has_drilldown
            and self.has_recommendations
        )


def _any_match(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(p.search(text) for p in patterns)


def validate_markdown(markdown: str) -> MarkdownReport:
    """Inspect `markdown` and report which NetoAI sections are present."""
    if not isinstance(markdown, str):
        return MarkdownReport(issues=["response is not a string"])
    report = MarkdownReport()
    report.has_final_verdict = _any_match(REQUIRED_FINAL_VERDICT, markdown)
    report.has_key_findings = _any_match(REQUIRED_KEY_FINDINGS, markdown)
    report.has_drilldown = bool(SOFT_DRILLDOWN.search(markdown))
    report.has_recommendations = _any_match(SOFT_RECOMMENDATIONS, markdown)
    if not report.has_final_verdict:
        report.issues.append("missing 'Final Verdict' or 'Conclusion' section")
    if not report.has_key_findings:
        report.issues.append("missing 'Key Observations' or 'Key Findings' section")
    if not report.has_drilldown:
        report.issues.append("no per-path/customer/hypothesis drill-down detected (soft)")
    if not report.has_recommendations:
        report.issues.append("no 'Recommendations' / 'Next Steps' section (soft)")
    return report


__all__ = [
    "MarkdownReport",
    "validate_markdown",
]

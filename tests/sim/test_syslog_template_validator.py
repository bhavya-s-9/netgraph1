"""CI gate for vendor syslog template validation.

Per `docs_netgraph/00-implementation_plan.md` Iter 2 exit criterion:
"Syslog output matches real vendor formats (regex-validated against
published vendor docs)." Runs the full catalogue × vendor matrix and
fails if any declared template doesn't round-trip via its vendor regex.
"""

from __future__ import annotations

import pytest

from scripts.validate_syslog_templates import validate


@pytest.mark.fast
def test_all_vendor_syslog_templates_round_trip() -> None:
    report = validate()
    assert report.failed == 0, (
        f"{report.failed} template(s) failed: "
        + ", ".join(
            f"{r.fault_id}/{r.vendor}" for r in report.results if not r.parsed
            and "non-syslog" not in (r.error or "")
        )
    )
    assert report.passed >= 150, "expected most templates to round-trip"


@pytest.mark.fast
def test_validator_skips_ericsson_correctly() -> None:
    """Ericsson is Prometheus-only per ADR-0018; validator must skip not fail."""
    report = validate()
    eric_skipped = [
        r for r in report.results
        if r.vendor == "ericsson" and "non-syslog" in (r.error or "")
    ]
    assert eric_skipped, "expected Ericsson entries to be skipped, not failed"

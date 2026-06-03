"""Vendor syslog regex validation across the full fault catalogue.

Per `docs_netgraph/00-implementation_plan.md` Iter 2 exit criterion:
"Syslog output matches real vendor formats (regex-validated against
published vendor docs)."

What it does:
1. Loads the catalogue.
2. For every fault × vendor in `syslog_templates`:
   a. Substitutes placeholder values into the template body.
   b. Wraps the body with the vendor's SyslogBuilder.
   c. Runs the vendor parser regex over the resulting wire line.
3. Reports pass/fail per fault × vendor.
4. Exits 0 only when 100% of declared templates round-trip.

Run:
    python scripts/validate_syslog_templates.py
    python scripts/validate_syslog_templates.py --vendor cisco_iosxe
    python scripts/validate_syslog_templates.py --json > out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from src.sim.scenarios.loader import load_catalogue
from src.sim.vendors import get_vendor_model
from src.sim.vendors.base import (
    FACILITY_LOCAL7,
    SEVERITY_BY_NAME,
    SyslogContext,
)

PLACEHOLDERS = {
    "interface":   "GigabitEthernet0/0/1",
    "ifindex":     521,
    "neighbor":    "10.0.1.2",
    "peer":        "10.0.1.2",
    "prefix":      "203.0.113.0/24",
    "mask":        "24",
    "value":       1500,
    "time":        "120",
    "pid":         "1",
    "interface_a": "GigabitEthernet0/0/1",
    "next_hop":    "10.0.0.1",
    "src_ip":      "10.0.0.5",
    "dst_ip":      "10.0.0.9",
    "neighbor_a":  "10.0.2.5",
    "lsp_name":    "TUNNEL-FRA-MUC",
    "tunnel_id":   "100",
    "reason":      "HoldTimeExpired",
    "error_code":  "PathErr",
    "session":     "session-1",
    "mac":         "00:11:22:33:44:55",
    "vlan":        "100",
    "port":        "Gig0/0/1",
    "queue":       "0",
    "class":       "best-effort",
    "rate":        "1000",
    "jitter":      "50",
    "area":        "0.0.0.0",
    "user":        "admin",
    "src":         "console",
    "tty":         "vty0",
    "process":     "rpd",
    "amf_id":      "amf-instance-01",
    "smf_id":      "smf-instance-01",
    "upf_id":      "upf-instance-01",
    "nrf_id":      "nrf-instance-01",
    "ausf_id":     "ausf-instance-01",
    "nf_id":       "amf-instance-01",
    "snssai":      "1-000001",
    "latency_ms":  "120",
    "target_ms":   "50",
    "n_customers": "1500",
    "pct":         "85",
    "window":      "60s",
    "cpu_pct":     "92",
    "path_name":   "path-1",
    "sensor":      "INLET",
    "temp":        "72",
    "fan_id":      "0/FT2",
    "psu_id":      "0/PSU1",
    "module_id":   "0/5",
    "card_id":     "5",
    "watts":       "120",
    "volts":       "48",
    "rpm":         "0",
    "amperes":     "0.5",
    "threshold":   "70",
}


@dataclass(slots=True)
class TemplateResult:
    fault_id: str
    vendor: str
    template: str
    rendered: str
    parsed: bool
    captured_hostname: str | None = None
    error: str | None = None


@dataclass(slots=True)
class Report:
    total: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    results: list[TemplateResult] = field(default_factory=list)

    @property
    def pass_rate(self) -> float:
        denom = self.total - self.skipped
        return (self.passed / denom) if denom else 0.0


def _render_body(template: str) -> str:
    """Fill template placeholders with realistic-shape values."""
    out = template
    for key, val in PLACEHOLDERS.items():
        out = out.replace("{" + key + "}", str(val))
    # Any remaining {placeholder} → "test"
    while True:
        left = out.find("{")
        if left == -1:
            break
        right = out.find("}", left)
        if right == -1:
            break
        token = out[left:right + 1]
        out = out.replace(token, "test")
    return out


def _build_ctx(vendor: str, body: str) -> SyslogContext:
    ts = datetime(2026, 3, 5, 14, 32, 11, tzinfo=UTC)
    return SyslogContext(
        hostname="PE-FRA-03",
        ts_iso=ts.isoformat().replace("+00:00", "Z"),
        ts_bsd="Mar  5 14:32:11",
        severity_num=SEVERITY_BY_NAME["error"],
        facility=FACILITY_LOCAL7,
        process_name=(
            "rpd" if vendor == "juniper_junos"
            else ("bgp" if vendor == "cisco_iosxr" else "")
        ),
        process_pid=(
            1453 if vendor == "juniper_junos"
            else (1056 if vendor == "cisco_iosxr" else 0)
        ),
        sequence=472,
        message=body,
    )


def validate(vendor_filter: str | None = None) -> Report:
    catalogue = load_catalogue()
    report = Report()
    for fault in catalogue.faults:
        for vendor_id, template in fault.syslog_templates.items():
            if vendor_id.startswith("_"):
                continue
            if vendor_filter and vendor_id != vendor_filter:
                continue
            report.total += 1
            model = get_vendor_model(vendor_id)  # type: ignore[arg-type]
            if model.syslog_builder is None or model.syslog_parser is None:
                report.skipped += 1
                report.results.append(TemplateResult(
                    fault_id=fault.fault_id, vendor=vendor_id,
                    template=template, rendered="",
                    parsed=False,
                    error="vendor uses non-syslog channel",
                ))
                continue
            body = _render_body(template)
            # Multi-line templates: validate first line only (some vendors
            # emit a pair of messages e.g. ADJCHANGE-down + ADJCHANGE-up).
            body_first = body.split("\n", 1)[0]
            ctx = _build_ctx(vendor_id, body_first)
            line = model.format_syslog(ctx)
            if line is None:
                report.failed += 1
                report.results.append(TemplateResult(
                    fault_id=fault.fault_id, vendor=vendor_id,
                    template=template, rendered="", parsed=False,
                    error="builder returned None",
                ))
                continue
            m = model.syslog_parser.match(line)
            if m is None:
                report.failed += 1
                report.results.append(TemplateResult(
                    fault_id=fault.fault_id, vendor=vendor_id,
                    template=template, rendered=line, parsed=False,
                    error="parser regex did not match",
                ))
                continue
            report.passed += 1
            report.results.append(TemplateResult(
                fault_id=fault.fault_id, vendor=vendor_id,
                template=template, rendered=line, parsed=True,
                captured_hostname=m.group("hostname"),
            ))
    return report


def _print_report(report: Report) -> None:
    print(f"Total templates: {report.total}")
    print(f"  passed:  {report.passed}")
    print(f"  failed:  {report.failed}")
    print(f"  skipped: {report.skipped} (non-syslog vendor)")
    print(f"  pass rate: {report.pass_rate:.1%}")
    if report.failed:
        print()
        print("Failures:")
        for r in report.results:
            if not r.parsed and "non-syslog" not in (r.error or ""):
                print(f"  {r.fault_id:35s} {r.vendor:15s} {r.error}")
                if r.rendered:
                    print(f"    rendered: {r.rendered}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--vendor", help="Only validate one vendor")
    p.add_argument("--json", action="store_true",
                   help="Emit machine-readable JSON report")
    args = p.parse_args()
    report = validate(vendor_filter=args.vendor)
    if args.json:
        json.dump(
            {
                "total": report.total,
                "passed": report.passed,
                "failed": report.failed,
                "skipped": report.skipped,
                "pass_rate": report.pass_rate,
                "results": [asdict(r) for r in report.results],
            },
            sys.stdout, indent=2,
        )
        sys.stdout.write("\n")
    else:
        _print_report(report)
    return 0 if report.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

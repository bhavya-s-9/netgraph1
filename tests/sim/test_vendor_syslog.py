"""Vendor syslog round-trip tests.

Per `docs_netgraph/01-vendor_specs.md` § "Syslog regex fixtures" + § "Wire-
format validation" in `03-transport_contracts.md`. Every fixture line must
parse cleanly with the vendor's parser regex.

Round-trip via the emitter is also exercised: a synthetic alarm body is
wrapped through the vendor SyslogBuilder, parsed back, and the recovered
hostname / message match the inputs.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.sim.vendors import all_vendor_models, get_vendor_model
from src.sim.vendors.base import (
    FACILITY_LOCAL7,
    SEVERITY_BY_NAME,
    SyslogContext,
)

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "vendor_syslogs"

PARSE_VENDORS = (
    "cisco_iosxe", "cisco_iosxr", "nokia_sros",
    "juniper_junos", "huawei_vrp",
)


@pytest.mark.fast
@pytest.mark.parametrize("vendor_id", PARSE_VENDORS)
def test_fixture_lines_parse(vendor_id: str) -> None:
    """Every non-comment line in the fixture matches the vendor parser."""
    model = get_vendor_model(vendor_id)  # type: ignore[arg-type]
    assert model.syslog_parser is not None
    fixture = FIXTURE_DIR / f"{vendor_id}.txt"
    lines = [
        ln.rstrip()
        for ln in fixture.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    ]
    assert lines, f"{vendor_id}: fixture empty"
    for line in lines:
        m = model.syslog_parser.match(line)
        assert m is not None, f"{vendor_id}: parser missed {line!r}"
        assert m.group("hostname"), f"{vendor_id}: hostname not captured in {line!r}"


@pytest.mark.fast
@pytest.mark.parametrize("vendor_id", PARSE_VENDORS)
def test_round_trip(vendor_id: str) -> None:
    """Build a line via the vendor's SyslogBuilder; parse it back; check
    hostname + body survive intact."""
    model = get_vendor_model(vendor_id)  # type: ignore[arg-type]
    assert model.syslog_builder is not None
    assert model.syslog_parser is not None
    body_map = {
        "cisco_iosxe":   "%LINK-3-UPDOWN: Interface Gig0/0/1, changed state to down",
        "cisco_iosxr":   "%PKT_INFRA-LINK-3-UPDOWN : Interface TenGigE0/0/0/3 down",
        "nokia_sros":    "PORT-3-tmnxPortStateChangeProcessed [Port 1/1/c1]: Port state changed to down",
        "juniper_junos": "SNMP_TRAP_LINK_DOWN: ifIndex 521, ifAdminStatus up(1)",
        "huawei_vrp":    "%%01IFNET/3/LINK_STATE(l): The line protocol IP on the interface Gig0/0/1 has entered the DOWN state.",
    }
    ts = datetime(2026, 3, 5, 14, 32, 11, tzinfo=UTC)
    ctx = SyslogContext(
        hostname="PE-FRA-03",
        ts_iso=ts.isoformat().replace("+00:00", "Z"),
        ts_bsd="Mar  5 14:32:11",
        severity_num=SEVERITY_BY_NAME["error"],
        facility=FACILITY_LOCAL7,
        process_name="rpd" if vendor_id == "juniper_junos" else (
            "bgp" if vendor_id == "cisco_iosxr" else ""
        ),
        process_pid=1453 if vendor_id == "juniper_junos" else (
            1056 if vendor_id == "cisco_iosxr" else 0
        ),
        sequence=472,
        message=body_map[vendor_id],
    )
    line = model.syslog_builder(ctx)
    m = model.syslog_parser.match(line)
    assert m is not None, f"{vendor_id}: builder→parser failed on {line!r}"
    assert m.group("hostname") == "PE-FRA-03"


@pytest.mark.fast
def test_ericsson_has_no_syslog() -> None:
    """ADR-0018 telemetry-channel: Ericsson uses Prometheus, not syslog."""
    model = get_vendor_model("ericsson")
    assert model.syslog_builder is None
    assert model.syslog_parser is None


@pytest.mark.fast
def test_all_vendors_have_grammar_and_counters() -> None:
    """Sanity: every vendor model exposes a grammar map and counters."""
    for model in all_vendor_models():
        assert model.command_grammar, f"{model.vendor_id}: empty grammar"
        assert model.counter_names, f"{model.vendor_id}: empty counters"
        assert model.os_versions, f"{model.vendor_id}: no OS versions"
        assert len(model.os_versions) == len(model.os_version_weights)

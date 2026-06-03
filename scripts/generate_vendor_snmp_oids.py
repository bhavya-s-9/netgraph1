"""Generate per-vendor SNMP OID YAML files from the fault catalogue.

Per `docs_netgraph/01-vendor_specs.md` the canonical per-vendor fault→OID
mapping lives at `src/sim/vendors/{vendor}_snmp_oids.yaml`. The catalogue
already carries the same data inside each `Fault.snmp_oids` array; this
script materialises the cross-cut so the SNMP emitter (and external tooling)
can load it without parsing the full catalogue.

Run:
    python scripts/generate_vendor_snmp_oids.py
"""

from __future__ import annotations

from pathlib import Path

import yaml  # type: ignore[import-untyped]

from src.sim.scenarios.loader import load_catalogue
from src.sim.vendors import all_vendor_models

OUT_DIR = Path(__file__).resolve().parents[1] / "src" / "sim" / "vendors"


def build() -> dict[str, dict[str, dict[str, object]]]:
    """Return {vendor_id: {fault_id: {oid, varbinds}}}."""
    catalogue = load_catalogue()
    per_vendor: dict[str, dict[str, dict[str, object]]] = {
        m.vendor_id: {} for m in all_vendor_models()
    }
    for fault in catalogue.faults:
        for entry in fault.snmp_oids:
            if entry.vendor not in per_vendor:
                continue
            per_vendor[entry.vendor][fault.fault_id] = {
                "oid": entry.oid,
                "varbinds": dict(entry.varbinds),
            }
    return per_vendor


def write() -> list[Path]:
    out = build()
    written: list[Path] = []
    for vendor, mapping in out.items():
        path = OUT_DIR / f"{vendor}_snmp_oids.yaml"
        payload = {
            "vendor": vendor,
            "source": "derived from data/fault_catalogue.json",
            "count": len(mapping),
            "faults": dict(sorted(mapping.items())),
        }
        path.write_text(
            yaml.safe_dump(payload, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )
        written.append(path)
    return written


if __name__ == "__main__":
    for p in write():
        print(f"wrote {p}")

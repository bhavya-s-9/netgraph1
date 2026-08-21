"""Postgres client skeleton — Phase 0 in-memory + JSON-on-disk backing,
Phase 1 swap to real psycopg + pgvector.

Tables modelled:
- customers, services, history (counters), audit_chain, workspaces.

This module exposes a `PostgresClient` Protocol-compatible class. v3 only
needs to swap the implementation, not the call sites.
"""

from __future__ import annotations

import json
from dataclasses import asdict, fields
from datetime import date
from pathlib import Path
from typing import Any

from src.sim.bss.models import (
    CarrierConstraint,
    ContractedSLA,
    Customer,
    PathSegment,
    Service,
)

ROOT = Path(__file__).resolve().parents[3]
PG_DATA_DIR = ROOT / "data" / "manifest" / "postgres"
MANIFEST_DIR = ROOT / "data" / "manifest"


def _known(cls) -> set[str]:
    return {f.name for f in fields(cls)}


def _customer_from_dict(d: dict[str, Any]) -> Customer:
    known = _known(Customer)
    payload = {k: v for k, v in d.items() if k in known}
    if "secondary_pops" in payload and payload["secondary_pops"] is not None:
        payload["secondary_pops"] = tuple(payload["secondary_pops"])
    return Customer(**payload)


def _service_from_dict(d: dict[str, Any]) -> Service:
    known = _known(Service)
    payload = {k: v for k, v in d.items() if k in known}
    # Nested dataclasses + tuple fields.
    if "contracted_sla" in payload and isinstance(payload["contracted_sla"], dict):
        sla_payload = {
            k: v for k, v in payload["contracted_sla"].items() if k in _known(ContractedSLA)
        }
        if "excluded_event_types" in sla_payload:
            sla_payload["excluded_event_types"] = tuple(sla_payload["excluded_event_types"] or ())
        payload["contracted_sla"] = ContractedSLA(**sla_payload)
    if "carrier_constraints" in payload and isinstance(payload["carrier_constraints"], dict):
        cc_payload = {
            k: v for k, v in payload["carrier_constraints"].items() if k in _known(CarrierConstraint)
        }
        for tup_field in ("must_use", "must_avoid"):
            if tup_field in cc_payload:
                cc_payload[tup_field] = tuple(cc_payload[tup_field] or ())
        payload["carrier_constraints"] = CarrierConstraint(**cc_payload)
    if "path_segments" in payload and payload["path_segments"]:
        payload["path_segments"] = tuple(
            PathSegment(**{k: v for k, v in seg.items() if k in _known(PathSegment)})
            for seg in payload["path_segments"]
        )
    if "service_path" in payload and payload["service_path"]:
        payload["service_path"] = tuple(tuple(hop) for hop in payload["service_path"])
    # `default=str` during asdict serialises date -> isoformat string.
    for date_field in ("activation_date", "contract_end_date"):
        v = payload.get(date_field)
        if isinstance(v, str):
            payload[date_field] = date.fromisoformat(v)
    return Service(**payload)


class PostgresClient:
    """In-memory + JSONL-on-disk backing. Phase 1 → real psycopg."""

    def __init__(self) -> None:
        self._customers: dict[str, Customer] = {}
        self._services: dict[str, Service] = {}

    # ── Customers ──
    def upsert_customers(self, customers: list[Customer]) -> int:
        for c in customers:
            self._customers[c.id] = c
        PG_DATA_DIR.mkdir(parents=True, exist_ok=True)
        (PG_DATA_DIR / "customers.jsonl").write_text(
            "\n".join(json.dumps(asdict(c), default=str) for c in customers),
            encoding="utf-8",
        )
        return len(customers)

    def get_customer(self, customer_id: str) -> Customer | None:
        return self._customers.get(customer_id)

    def list_customers(self, limit: int = 100, offset: int = 0) -> list[Customer]:
        items = list(self._customers.values())
        return items[offset:offset + limit]

    # ── Services ──
    def upsert_services(self, services: list[Service]) -> int:
        for s in services:
            self._services[s.id] = s
        PG_DATA_DIR.mkdir(parents=True, exist_ok=True)
        (PG_DATA_DIR / "services.jsonl").write_text(
            "\n".join(json.dumps(asdict(s), default=str) for s in services),
            encoding="utf-8",
        )
        return len(services)

    def get_service(self, service_id: str) -> Service | None:
        return self._services.get(service_id)

    def list_services_for_customer(self, customer_id: str) -> list[Service]:
        return [s for s in self._services.values() if s.customer_id == customer_id]

    def services_traversing_device(self, hostname: str) -> list[Service]:
        return [
            s for s in self._services.values()
            if any(hop[0] == hostname for hop in s.service_path)
        ]

    def services_traversing_link(self, device_a: str, device_b: str) -> list[Service]:
        out: list[Service] = []
        for s in self._services.values():
            hosts = [hop[0] for hop in s.service_path]
            for i in range(len(hosts) - 1):
                if {hosts[i], hosts[i + 1]} == {device_a, device_b}:
                    out.append(s)
                    break
        return out

    # ── Health check ──
    def ping(self) -> bool:
        return True

    # ── Bootstrap-on-startup loader ──
    def load_from_manifest(self, manifest_dir: Path = MANIFEST_DIR) -> tuple[int, int]:
        """Load customers + services from the bootstrap-produced JSONs.

        Returns (customer_count, service_count). Used by Twin's app lifespan
        so a fresh process picks up the BSS data the agents need.
        """
        customers_path = manifest_dir / "customers.json"
        services_path = manifest_dir / "services.json"
        c_count = s_count = 0
        if customers_path.exists():
            try:
                rows = json.loads(customers_path.read_text(encoding="utf-8"))
                customers = [_customer_from_dict(r) for r in rows]
                for c in customers:
                    self._customers[c.id] = c
                c_count = len(customers)
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        if services_path.exists():
            try:
                rows = json.loads(services_path.read_text(encoding="utf-8"))
                services = [_service_from_dict(r) for r in rows]
                for s in services:
                    self._services[s.id] = s
                s_count = len(services)
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        return c_count, s_count


_GLOBAL: PostgresClient | None = None


def client() -> PostgresClient:
    global _GLOBAL
    if _GLOBAL is None:
        _GLOBAL = PostgresClient()
    return _GLOBAL


def reset_client() -> None:
    """For tests only — drops in-memory state."""
    global _GLOBAL
    _GLOBAL = None


__all__ = ["PG_DATA_DIR", "PostgresClient", "client", "reset_client"]

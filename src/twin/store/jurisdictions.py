"""Jurisdictions / data residency catalog loader."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from src.sim.topology.sites import ALL_SITES

_YAML = Path(__file__).resolve().parents[3] / "data" / "jurisdictions_v2.yaml"


@dataclass(frozen=True, slots=True)
class Jurisdiction:
    id: str
    name: str
    countries: tuple[str, ...]
    eligible_carriers: tuple[str, ...]
    eligible_pops: tuple[str, ...]
    excluded_paths_via: tuple[str, ...]
    excluded_cloud_zones: tuple[str, ...]
    notes: str | None


@lru_cache(maxsize=1)
def all_jurisdictions() -> tuple[Jurisdiction, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    all_pops = tuple(s.id for s in ALL_SITES)
    out: list[Jurisdiction] = []
    for r in raw["jurisdictions"]:
        elig_pops = r.get("eligible_pops")
        if elig_pops == "ALL":
            pops = all_pops
        else:
            pops = tuple(elig_pops or ())
        out.append(
            Jurisdiction(
                id=r["id"],
                name=r["name"],
                countries=tuple(r.get("countries") or ()),
                eligible_carriers=tuple(r.get("eligible_carriers") or ()),
                eligible_pops=pops,
                excluded_paths_via=tuple(r.get("excluded_paths_via") or ()),
                excluded_cloud_zones=tuple(r.get("excluded_cloud_zones") or ()),
                notes=r.get("notes"),
            )
        )
    return tuple(out)


def jurisdiction_by_id(jur_id: str) -> Jurisdiction:
    for j in all_jurisdictions():
        if j.id == jur_id:
            return j
    raise KeyError(f"unknown jurisdiction: {jur_id!r}")


def jurisdictions_for_country(country: str) -> tuple[Jurisdiction, ...]:
    return tuple(j for j in all_jurisdictions() if country in j.countries)


# Schrems II — auto-applied EU→US data-transfer restriction.
# When an EU customer is connecting to US cloud regions, the customer's
# implicit jurisdiction set includes GDPR + this constraint. Solver enforces.
SCHREMS_II_BLOCKED_DESTINATIONS: tuple[str, ...] = (
    "aws_us_east_1", "aws_us_east_2", "aws_us_west_1", "aws_us_west_2",
    "azure_eastus", "azure_westus", "azure_centralus",
    "gcp_us_central1", "gcp_us_east1", "gcp_us_west1",
)


def implicit_jurisdictions_for_eu_customer(country: str) -> tuple[Jurisdiction, ...]:
    """EU customers automatically inherit GDPR + Schrems II constraints."""
    eu_countries = {
        "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR",
        "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL",
        "PT", "RO", "SE", "SI", "SK", "IS", "LI", "NO",
    }
    if country not in eu_countries:
        return ()
    result: list[Jurisdiction] = []
    for jid in ("gdpr_eu",):
        try:
            result.append(jurisdiction_by_id(jid))
        except KeyError:
            pass
    return tuple(result)


def schrems_ii_blocks_destination(cloud_zone_id: str) -> bool:
    """Return True if Schrems II blocks an EU customer reaching this zone."""
    return cloud_zone_id in SCHREMS_II_BLOCKED_DESTINATIONS


__all__ = [
    "Jurisdiction",
    "SCHREMS_II_BLOCKED_DESTINATIONS",
    "all_jurisdictions",
    "implicit_jurisdictions_for_eu_customer",
    "jurisdiction_by_id",
    "jurisdictions_for_country",
    "schrems_ii_blocks_destination",
]

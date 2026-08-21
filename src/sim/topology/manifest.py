"""Topology manifest — JSON serialisation + hash for reproducibility."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.sim.topology.models import Topology


def to_dict(topology: Topology) -> dict[str, Any]:
    return {
        "seed": topology.seed,
        "devices": [asdict(d) for d in topology.devices],
        "links": [asdict(l) for l in topology.links],
        "device_count": len(topology.devices),
        "link_count": len(topology.links),
    }


def topology_hash(topology: Topology) -> str:
    """Stable SHA-256 over the canonical topology — same seed always matches."""
    canonical = {
        "seed": topology.seed,
        "devices": sorted([asdict(d) for d in topology.devices],
                          key=lambda d: d["hostname"]),
        "links": sorted([asdict(l) for l in topology.links],
                        key=lambda l: (l["a"], l["b"], l["a_interface"])),
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def write(topology: Topology, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = to_dict(topology)
    payload["topology_hash"] = topology_hash(topology)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


__all__ = ["to_dict", "topology_hash", "write"]

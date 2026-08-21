"""BGP-LS-derived topology source (Round-5 primary path).

Per-device polling inverts the correct ingest pattern for backbone topology.
RFC 7752 BGP-LS gives a single collector listener that receives a continuous
stream of {node, link, prefix} LSPs from each area's BGP speaker. In v2 we
emulate by loading the manifest and exposing it through a BGP-LS-shaped
JSON API; in v3 swap in a real ExaBGP / gobgp / openbgpd peer with
capability afi/safi=BGP-LS.

Audit gap #18 (docstring honesty): the payloads here are *derived* from
BGP-LS NLRI semantics — same key fields (router_id, local_node, te_metric,
max_bandwidth) — but they are not raw NLRI TLV byte structures. The v3 swap
will replace this module with a real BGP-LS speaker that produces TLVs;
agents/solver consume the same JSON shape either way.

Audit gap #16 (mtime check): the loader re-reads the manifest if its mtime
has changed, so a re-bootstrap (during a demo, or in a long-running dev
session) is picked up without a process restart.

Audit gap #17 (incremental deltas): every load computes a topology hash and
stores prior loads in a small history. `changes_since(prev_hash)` returns
the node/link diff since that snapshot — Phase 2 solver can ask "what
changed in the last 60 seconds?" instead of always re-ingesting everything.
"""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

_MANIFEST = Path(__file__).resolve().parents[3] / "data" / "manifest" / "topology.json"
HISTORY_DEPTH = 8

NlriType = Literal["node", "link", "ipv4_prefix", "ipv6_prefix"]


@dataclass(frozen=True, slots=True)
class BgpLsNlri:
    nlri_type: NlriType
    payload: dict[str, Any]


@dataclass
class _ManifestCache:
    path: Path = _MANIFEST
    data: dict[str, Any] = field(
        default_factory=lambda: {"devices": [], "links": [], "topology_hash": "uninitialised"}
    )
    mtime: float | None = None
    history: OrderedDict[str, dict[str, Any]] = field(default_factory=OrderedDict)
    captured_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return self.data
        mtime = self.path.stat().st_mtime
        if self.mtime == mtime and self.data.get("topology_hash") != "uninitialised":
            return self.data
        new_data = json.loads(self.path.read_text(encoding="utf-8"))
        self.data = new_data
        self.mtime = mtime
        self.captured_at = datetime.now(UTC)
        topo_hash = self._hash(new_data)
        self.history[topo_hash] = {
            "captured_at": self.captured_at.isoformat(),
            "nodes": {d["hostname"]: d for d in new_data.get("devices", [])},
            "links": {
                _link_key(link): link for link in new_data.get("links", [])
            },
        }
        while len(self.history) > HISTORY_DEPTH:
            self.history.popitem(last=False)
        return new_data

    @staticmethod
    def _hash(data: dict[str, Any]) -> str:
        # Prefer the manifest's own hash when present (canonical sort already
        # done at write time). Fall back to a cheap re-hash.
        h = data.get("topology_hash")
        if isinstance(h, str) and h:
            return h
        blob = json.dumps(
            {"devices": data.get("devices", []), "links": data.get("links", [])},
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def reset(self) -> None:
        self.data = {"devices": [], "links": [], "topology_hash": "uninitialised"}
        self.mtime = None
        self.history.clear()


_CACHE = _ManifestCache()


def _link_key(link: dict[str, Any]) -> str:
    """A stable identity for a link across loads."""
    return link.get("link_id") or f"{link['a']}--{link['b']}--{link.get('a_interface', '')}"


def _load() -> dict[str, Any]:
    return _CACHE.load()


def reset_cache() -> None:
    _CACHE.reset()


def list_nodes() -> list[BgpLsNlri]:
    return [
        BgpLsNlri(
            nlri_type="node",
            payload={
                "router_id": d["loopback_ip"],
                "hostname": d["hostname"],
                "site_id": d["site_id"],
                "as_number": 5511,
                "is_ipv4": True,
                "is_ipv6": True,
            },
        )
        for d in _load()["devices"]
    ]


def list_links() -> list[BgpLsNlri]:
    out: list[BgpLsNlri] = []
    for link in _load()["links"]:
        if link.get("link_role") != "data_plane":
            continue
        out.append(
            BgpLsNlri(
                nlri_type="link",
                payload={
                    "local_node": link["a"],
                    "remote_node": link["b"],
                    "local_interface": link["a_interface"],
                    "remote_interface": link["b_interface"],
                    "local_ip": link["a_ip"],
                    "remote_ip": link["b_ip"],
                    "te_metric": link["isis_metric"],
                    "max_bandwidth_gbps": link["capacity_gbps"],
                    "link_type": link["link_type"],
                    "carrier_id": link.get("carrier_id"),
                    "cable_system_id": link.get("cable_system_id"),
                },
            )
        )
    return out


def topology_snapshot() -> dict[str, Any]:
    data = _load()
    return {
        "captured_at": _CACHE.captured_at.isoformat(),
        "source": "bgp_ls_collector_v2_sim",
        "shape": "bgp_ls_derived_json",  # audit gap #18: NOT raw NLRI TLVs
        "topology_hash": _CACHE._hash(data),
        "node_count": len(data["devices"]),
        "link_count_data_plane": sum(
            1 for link in data["links"] if link.get("link_role") == "data_plane"
        ),
        "nodes": [n.payload for n in list_nodes()],
        "links": [link.payload for link in list_links()],
    }


def changes_since(prev_hash: str | None) -> dict[str, Any]:
    """Incremental delta — audit gap #17.

    If `prev_hash` is unknown to us (not in history), we return a full
    snapshot tagged `kind="full_snapshot"`. Otherwise we diff node and link
    sets between `prev_hash` and the current load.
    """
    _load()
    current_hash = _CACHE._hash(_CACHE.data)
    history = _CACHE.history
    if prev_hash is None or prev_hash not in history or current_hash not in history:
        return {
            "kind": "full_snapshot",
            "prev_hash": prev_hash,
            "current_hash": current_hash,
            "snapshot": topology_snapshot(),
        }
    if prev_hash == current_hash:
        return {
            "kind": "delta",
            "prev_hash": prev_hash,
            "current_hash": current_hash,
            "added_nodes": [],
            "removed_nodes": [],
            "added_links": [],
            "removed_links": [],
        }
    prev = history[prev_hash]
    curr = history[current_hash]
    added_nodes = sorted(set(curr["nodes"]) - set(prev["nodes"]))
    removed_nodes = sorted(set(prev["nodes"]) - set(curr["nodes"]))
    added_links = sorted(set(curr["links"]) - set(prev["links"]))
    removed_links = sorted(set(prev["links"]) - set(curr["links"]))
    return {
        "kind": "delta",
        "prev_hash": prev_hash,
        "current_hash": current_hash,
        "added_nodes": added_nodes,
        "removed_nodes": removed_nodes,
        "added_links": added_links,
        "removed_links": removed_links,
    }

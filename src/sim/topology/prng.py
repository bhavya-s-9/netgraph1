"""Deterministic per-label PRNG streams.

Per `docs_netgraph/01-topology_algorithms.md` "PRNG seed tree".

Any topology-generation concern that needs randomness asks the central PRNG
for a labelled `random.Random` stream. Adding a new concern means adding a
new label — never reuse `root` directly. Same root seed → same outputs across
runs and platforms (blake2b is endianness-stable; random.Random uses a
deterministic Mersenne Twister).
"""

from __future__ import annotations

import hashlib
import random
from typing import Final

# Reserved labels. Adding a generator concern? Add the label here so collisions
# become a typecheck-visible mistake.
LABELS: Final[frozenset[str]] = frozenset(
    {
        "sites",
        "devices.cisco_iosxe",
        "devices.cisco_iosxr",
        "devices.nokia_sros",
        "devices.juniper_junos",
        "devices.huawei_vrp",
        "devices.ericsson",
        "devices.fw_vnf",
        "links.backbone",
        "links.metro",
        "links.5g",
        "links.optical",
        "links.dcfabric",
        "links.sdwan",
        "ip_plan.loopback",
        "ip_plan.transit",
        "ip_plan.customer",
        "bgp.as_assignment",
        "igp.isis_metric",
        "customers.names",
        "customers.tier",
        "customers.attachment",
        "services.assignment",
        # SR/FlexAlgo + latency overlay (Decision 2, 2026-06-01).
        "sr.overlay",
    }
)


class PRNG:
    """Root → labelled-stream PRNG.

    `PRNG(seed).stream("sites")` returns the same `random.Random` instance
    every time it's called with the same seed + label, so consumers can hold
    a reference without re-seeding.
    """

    __slots__ = ("_cache", "_root_seed")

    def __init__(self, root_seed: int) -> None:
        self._root_seed = int(root_seed)
        self._cache: dict[str, random.Random] = {}

    def stream(self, label: str) -> random.Random:
        if label not in LABELS:
            raise KeyError(
                f"unregistered PRNG label {label!r}. Add it to src.sim.topology.prng.LABELS."
            )
        if label in self._cache:
            return self._cache[label]
        # blake2b yields a stable 8-byte digest; combine seed + label so the
        # per-stream seed cannot collide with another label even on lookalikes.
        material = f"{self._root_seed}:{label}".encode()
        digest = hashlib.blake2b(material, digest_size=8).digest()
        sub_seed = int.from_bytes(digest, "big", signed=False)
        rng = random.Random(sub_seed)
        self._cache[label] = rng
        return rng


__all__ = ["LABELS", "PRNG"]

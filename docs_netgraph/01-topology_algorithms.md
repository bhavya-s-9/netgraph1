# Topology Algorithms

How the 3000-device topology is constructed from a seed. Deterministic: same seed → same topology byte-for-byte. This file specifies the generator internals.

---

## Generator entry point

```python
def generate_topology(seed: int, profile: str = "standard") -> Topology:
    rng = PRNG(seed)
    sites = build_sites(rng)
    devices = build_devices(rng, sites, profile)
    links = build_links(rng, sites, devices)
    ip_plan = allocate_ips(devices, links)
    bgp_plan = allocate_bgp(devices)
    igp_plan = allocate_igp_metrics(links)
    customers = build_customers(rng, sites)
    services = build_services(rng, customers, devices)
    return Topology(sites, devices, links, ip_plan, bgp_plan, igp_plan, customers, services)
```

---

## PRNG seed tree

A single root seed (`SIM_SEED`, default 1337) deterministically derives all subordinate streams:

```python
class PRNG:
    def __init__(self, root_seed: int):
        self.root = random.Random(root_seed)

    def stream(self, label: str) -> random.Random:
        h = hashlib.blake2b(f"{self.root.random()}:{label}".encode(), digest_size=8).digest()
        return random.Random(int.from_bytes(h, "big"))
```

Reserved labels and their consumers:

| Label | Consumer |
|---|---|
| `sites` | Site coordinates jitter |
| `devices.cisco_iosxe` | IOS-XE device hostnames, OS versions |
| `devices.cisco_iosxr` | IOS-XR device hostnames |
| `devices.nokia_sros` | Nokia hostnames |
| `devices.juniper_junos` | Juniper hostnames |
| `devices.huawei_vrp` | Huawei hostnames |
| `devices.ericsson` | Ericsson NF instance ids |
| `links.backbone` | Backbone pair selection |
| `links.metro` | Metro hub-spoke |
| `links.5g` | 5G SBI link selection |
| `ip_plan.loopback` | Loopback IP assignment |
| `ip_plan.transit` | Per-link transit IP |
| `bgp.as_assignment` | Customer AS allocation |
| `igp.isis_metric` | ISIS metric jitter around defaults |
| `customers.names` | Customer name synthesis |
| `customers.attachment` | Customer-to-service mapping |
| `customers.tier` | Customer SLA tier assignment (gold/silver/bronze) |

Adding a new generator concern requires a new label. Never reuse the root PRNG directly.

---

## Site list

Hardcoded table of ~50 sites with real lat/lon. Site count is fixed per profile:

| Profile | Sites | Devices target |
|---|---|---|
| `lite` | 10 | 300 |
| `standard` | 50 | 3000 |
| `full` | 80 | 6000 |

```python
SITES = [
    # Tier 1 backbone (10)
    {"id": "PAR", "city": "Paris",    "country": "FR", "lat": 48.857, "lon":   2.352, "tier": 1},
    {"id": "LON", "city": "London",   "country": "UK", "lat": 51.507, "lon":  -0.128, "tier": 1},
    {"id": "FRA", "city": "Frankfurt","country": "DE", "lat": 50.110, "lon":   8.682, "tier": 1},
    {"id": "AMS", "city": "Amsterdam","country": "NL", "lat": 52.367, "lon":   4.904, "tier": 1},
    {"id": "MAD", "city": "Madrid",   "country": "ES", "lat": 40.416, "lon":  -3.703, "tier": 1},
    {"id": "NYC", "city": "New York", "country": "US", "lat": 40.713, "lon": -74.006, "tier": 1},
    {"id": "SFO", "city": "San Francisco","country":"US","lat":37.775,"lon":-122.418,"tier":1},
    {"id": "TYO", "city": "Tokyo",    "country": "JP", "lat": 35.682, "lon": 139.759, "tier": 1},
    {"id": "SIN", "city": "Singapore","country": "SG", "lat":  1.352, "lon": 103.819, "tier": 1},
    {"id": "STO", "city": "Stockholm","country": "SE", "lat": 59.329, "lon":  18.069, "tier": 1},
    # Sydney (SYD) is an optional Tier-2 site per ADR-0017; see 01-sites_full_list.md
    # Tier 2 metro (~32 per ADR-0017)
    {"id": "MIL", "city": "Milan",    "country": "IT", "lat": 45.464, "lon":   9.190, "tier": 2},
    # ... (full list in src/sim/topology/cities.py)
    # 5G core (~8) — co-located with Tier 1 / Tier 2 sites, marked separately
    {"id": "5G-PAR", "city": "Paris", "country": "FR", "lat": 48.857, "lon": 2.352, "tier": "5g_core"},
]
```

Weather zone and coverage class joined per site:

```python
def enrich_site(site, rng):
    site["weather_zone"] = koppen_lookup(site["lat"], site["lon"])
    site["coverage_class"] = rng_choice(rng, ["urban", "suburban", "rural"], weights=[0.6, 0.3, 0.1])
    return site
```

Köppen classification table embedded in `src/sim/topology/koppen.py` (~30 reference points per region).

---

## Role policy per tier

Concrete bill-of-materials per site:

```python
# Rebalanced per ADR-0017 to match 01-network_plan.md device-count table.
ROLE_POLICY = {
    1: {                                # Tier 1 backbone (10 sites)
        "P":      {"count": (4, 6),  "vendors": ["cisco_iosxr", "nokia_sros", "juniper_junos"]},
        "RR":     {"count": (2, 3),  "vendors": ["cisco_iosxr", "juniper_junos"]},
        "ROADM":  {"count": (3, 4),  "vendors": ["nokia_sros"]},
        "MGMT_SW":{"count": (2, 3),  "vendors": ["cisco_iosxe"]},
    },
    2: {                                # Tier 2 metro (32 sites)
        "PE":     {"count": (5, 8),  "vendors": ["cisco_iosxe","nokia_sros","juniper_junos","huawei_vrp"]},
        "CE":     {"count": (15,22), "vendors": ["cisco_iosxe","huawei_vrp"]},
        "AGG_SW": {"count": (5, 8),  "vendors": ["cisco_iosxe","huawei_vrp"]},
        "MGMT_SW":{"count": (2, 3),  "vendors": ["cisco_iosxe"]},
        "FW_VNF": {"count": (1, 2),  "vendors": ["cisco_iosxe"]},          # ADR-0017: virtual perimeter firewalls
        "VCPE":   {"count": (5, 10), "vendors": ["cisco_iosxe"]},
        "SDWAN_HUB":{"count": (1, 2),"vendors": ["cisco_iosxe","nokia_sros"]},
    },
    "5g_core": {
        "AMF":  {"count": (4, 6),  "vendors": ["ericsson"]},
        "SMF":  {"count": (4, 6),  "vendors": ["ericsson"]},
        "UPF":  {"count": (8,12),  "vendors": ["ericsson"]},
        "NSSF": {"count": (2, 3),  "vendors": ["ericsson"]},
        "AUSF": {"count": (2, 3),  "vendors": ["ericsson"]},
        "UDM":  {"count": (2, 3),  "vendors": ["ericsson"]},
        "PCF":  {"count": (2, 3),  "vendors": ["ericsson"]},
        "NRF":  {"count": (2, 2),  "vendors": ["ericsson"]},
        "UDR":  {"count": (1, 2),  "vendors": ["ericsson"]},
    },
    # DC fabric (per 01-topology_types.md "Leaf-Spine"): applies at all 8 5G
    # core sites + first 16 Tier-2 sites in canonical city order. ADR-0017.
    "dcfabric": {
        "LEAF":  {"count": (8,12), "vendors": ["cisco_iosxe", "cisco_iosxr"]},
        "SPINE": {"count": (2, 4), "vendors": ["cisco_iosxr"]},
    },
}
```

Count tuple `(min, max)` → uniform random pick per site using `rng.randint(min, max)`. Vendor per device picked uniformly from list (or weighted if specified).

Branch SD-WAN edges generated separately: one per customer branch, total ~700.

Expected fleet under this policy: ~2140 named devices + ~700 branch SDWAN_EDGE = ~2840. Per ADR-0017.

---

## Device hostname scheme

```
{site_id}-{role}-{NN}
```

Examples: `PAR-P-01`, `FRA-PE-04`, `5G-PAR-AMF-02`, `BJ-CE-12`.

Two-digit index padded. NN starts at 01 per (site, role). Branch SD-WAN edges use customer_id suffix: `EDGE-{customer_id}`.

---

## IP allocator

### Loopback

IPv4: `10.{region_octet}.{site_octet}.{device_octet}`

| Region | region_octet |
|---|---|
| EMEA | 0–63 |
| Americas | 64–127 |
| APAC | 128–191 |
| 5G core | 192–255 |

site_octet: index into site list. device_octet: index within site.

IPv6: `2001:db8:{site_hex}::{device_hex}`.

### Transit links

Per backbone/metro link: `/30` from `10.255.0.0/16` allocated in encounter order. IPv6 transit: `2001:db8:ffff::/64`.

Allocation function:

```python
def alloc_transit(rng_unused, taken: set) -> tuple[ipaddress.IPv4Network, ipaddress.IPv4Address, ipaddress.IPv4Address]:
    base = ipaddress.IPv4Network("10.255.0.0/16")
    for net in base.subnets(new_prefix=30):
        if net not in taken:
            taken.add(net)
            hosts = list(net.hosts())
            return net, hosts[0], hosts[1]
    raise ExhaustedError("transit IP pool empty")
```

### Customer-facing

Per customer: `/29` or `/27` from `10.{200+region_octet}.0.0/16`. Allocator picks smallest sufficient prefix per service bandwidth.

### Management

Fixed: `172.16.0.0/12`. Out-of-band; not in topology graph.

---

## BGP AS allocation

| Use | AS range |
|---|---|
| Backbone iBGP | `65000` (single AS) |
| Customer AS (private) | `65001`–`65535` round-robin per customer |
| Route reflectors | inherit `65000` |
| External peers (modelled abstractly) | from public AS allocation pool 1–64999 (sample) |

Round-robin allocation with hash-stable mapping `customer_id → AS = 65001 + (hash(customer_id) % 535)`.

---

## ISIS metric assignment

Default metric per link type:

| Link type | Default metric |
|---|---|
| `backbone` intra-region | 100 |
| `backbone` inter-region | 500 |
| `metro` PE↔P | 50 |
| `metro` CE↔PE | 20 |
| `optical` ROADM ring | 200 |
| `5g_n3` / `5g_n4` / `5g_n11` | 10 |
| `5g_nrf` | 5 |

Per-link jitter: `±10%` from PRNG stream `igp.isis_metric`.

OSPF cost = ISIS metric (same value used in both protocols).

---

## Backbone partial-mesh pick rule

For Tier 1 sites, build a partial mesh:

1. Each backbone site connects to its `K` geographically nearest siblings via great-circle distance. Default `K=3`.
2. Plus each site connects to at least one site in every other region (geographic diversity guarantee).
3. Plus add `M` random extra links until total backbone link count reaches `1.5 × site_count`. `M` computed deterministically.

```python
def build_backbone_links(sites, rng):
    tier1 = [s for s in sites if s["tier"] == 1]
    links = set()
    # 1. K nearest
    for s in tier1:
        for nb in nearest_k(s, tier1, k=3):
            links.add(frozenset([s["id"], nb["id"]]))
    # 2. Cross-region
    by_region = group_by(tier1, "region")
    for s in tier1:
        for other_region, members in by_region.items():
            if other_region == s["region"]: continue
            if not any(frozenset([s["id"], m["id"]]) in links for m in members):
                # pick nearest in other_region
                pick = nearest_k(s, members, k=1)[0]
                links.add(frozenset([s["id"], pick["id"]]))
    # 3. Random fill to target
    target = int(1.5 * len(tier1))
    candidates = [frozenset([a["id"], b["id"]]) for a in tier1 for b in tier1 if a["id"] != b["id"]]
    candidates = [c for c in candidates if c not in links]
    rng.shuffle(candidates)
    while len(links) < target and candidates:
        links.add(candidates.pop())
    return links
```

Each pair of sites links via 2–3 parallel physical links (chosen `rng.randint(2,3)`) for ECMP.

---

## Metro hub-spoke build

For each Tier 2 site:

1. Connect to nearest 2 Tier 1 backbone sites (dual-home)
2. Within site: every PE connects to every other PE (full mesh)
3. Every CE attaches to 2 of the PEs (random pick from PRNG `links.metro`)
4. Every AGG_SW attaches to 2 PEs

---

## 5G mesh build

For each 5G site:

1. Every NF registers with both NRF instances (`5g_nrf` link)
2. Every AMF connects to every SMF (`5g_n11`)
3. Every SMF connects to every UPF in same site (`5g_n4`)
4. Every UPF connects to every other UPF in same site (`5g_n3`)
5. Inter-site: AMF↔AMF for handover (`5g_n14`)

---

## Service path assignment

For each customer service:

1. Identify ingress device (CE or SDWAN-Edge near customer location)
2. Identify egress device (target service edge: another CE for VPN, internet edge for DIA, UPF for 5G slice)
3. Compute primary path via Dijkstra over ISIS metric
4. Compute backup path via Suurballe's K=2 (disjoint pair); if no disjoint path: backup_path = null
5. Bandwidth assignment per service type (table in `bss_generator.md`)

---

## Persistence after generation

```
1. Serialize Topology to topology_manifest.json (TMF-639 shape)
2. Insert devices, links into Neo4j via batch transactions (1000 nodes/tx)
3. Insert customers, services into Postgres
4. Emit "topology_ready" event for Twin loader
```

Time budget: < 5 seconds for full 3000-device build on a modern laptop.

---

## Determinism test

```python
def test_topology_reproducible():
    t1 = generate_topology(seed=1337, profile="standard")
    t2 = generate_topology(seed=1337, profile="standard")
    assert hash_topology(t1) == hash_topology(t2)

def hash_topology(t):
    canonical = canonical_serialize(t)   # sort all keys, sort all lists
    return hashlib.sha256(canonical.encode()).hexdigest()
```

Test runs on every CI build. Any non-determinism (e.g. set iteration order, dict order pre-3.7) breaks the test.

---

## Validation gates

After generation, before persistence:

1. Device count matches profile target ± 10%
2. Every device has at least one link
3. No orphan sites (every site has at least one device)
4. Total link count matches `~5100` for `standard` profile
5. Every customer has at least one service
6. Every service has primary_path with ≥ 1 device

Failure raises `TopologyValidationError`; sim refuses to start.

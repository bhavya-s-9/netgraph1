# BSS Generator

Customer and service synthesis for the simulated BSS/CRM. Deterministic per PRNG seed (see `topology_algorithms.md`). All names synthesised — no real persons or organisations.

---

## Goals

1. ~1800 customers reproducibly generated
2. Names plausible but not from real entities
3. Per-customer attributes consistent with region/language
4. Each customer has 1–5 services with realistic paths
5. SLA distribution skews realistic (more bronze than gold)

---

## Customer name generator

Names compose from two parts: a synthetic-sounding adjective/noun and an industry suffix.

```python
ADJECTIVES = [
    "Bluestone","Greenfield","Ironpeak","Quickwave","Silverline","Brightpath",
    "Northcrest","Stormhaven","Goldspire","Cloudburst","Embergate","Tidewater",
    "Highmark","Stonebrook","Stillwater","Foxglove","Brightway","Cinderfall",
    "Larkspur","Meridian","Polaris","Trailhead","Vanguard","Westwind"
]

NOUNS = [
    "Logistics","Holdings","Industries","Networks","Systems","Group",
    "Partners","Solutions","Services","Technologies","Communications","Capital",
    "Dynamics","Robotics","Analytics","Pharma","Energy","Foods",
    "Aerospace","Maritime","Automotive","Retail","Media","Mining"
]

INDUSTRY_SUFFIXES_PER_REGION = {
    "EMEA":   ["", "SA", "GmbH", "Ltd", "BV", "SpA"],
    "NA":     ["", "Inc", "LLC", "Corp"],
    "APAC":   ["", "Pte Ltd", "K.K.", "Co Ltd", "Pty Ltd"]
}
```

Function:

```python
def synth_customer_name(rng, region):
    adj = rng.choice(ADJECTIVES)
    noun = rng.choice(NOUNS)
    suffix = rng.choice(INDUSTRY_SUFFIXES_PER_REGION[region])
    return f"{adj} {noun}" + (f" {suffix}" if suffix else "")
```

Collision handling: if the generated name already exists, append a numeric suffix (`Bluestone Logistics #2`). Up to 9 suffixes per base; beyond that, force-regenerate with a different adjective.

---

## Customer record schema

```python
@dataclass
class Customer:
    id:               str        # cust_<8 hex>
    name:             str
    region:           Literal["EMEA","NA","APAC"]
    country:          str        # ISO-3166 alpha-2
    language:         Literal["en","fr","de","es","ja","zh","pt"]
    sla_tier:         Literal["gold","silver","bronze"]
    contact_methods:  list[Literal["sms","email","voice"]]
    contract_state:   Literal["active","suspended","trial","churned"]
    current_nps:      int        # -100 .. +100
    contract_monthly_eur: float
    metadata:         dict
```

---

## Distributions

### SLA tier

| Tier | Share |
|---|---|
| gold | 10% |
| silver | 30% |
| bronze | 60% |

Drawn from PRNG stream `customers.tier`.

### Region

Matches site distribution (~60% EMEA, 20% NA, 20% APAC).

### Country (per region)

Weighted picks reflecting realistic mix:

| Region | Countries |
|---|---|
| EMEA | FR (25%), DE (20%), UK (15%), ES (10%), IT (10%), NL (8%), SE (6%), ZA (3%), AE (3%) |
| NA | US (75%), CA (20%), MX (5%) |
| APAC | JP (25%), SG (15%), AU (15%), KR (15%), IN (15%), CN (10%), VN (5%) |

### Language

Derived from country mapping (e.g. FR→fr, JP→ja, US→en) with 10% override to "en" (multinational customers operating in English).

### Contact methods

Each customer holds a subset of `{sms, email, voice}`. Distribution:

- `{email}` only — 30%
- `{email, sms}` — 40%
- `{email, sms, voice}` — 25%
- `{voice}` only — 5%

Gold tier always includes voice; bronze never includes voice unless `{voice}` only.

### Contract state

- active — 85%
- trial — 7%
- suspended — 5%
- churned — 3% (no services attached; only present for realism)

Only `active` and `trial` customers get services.

### NPS

Per tier:

| Tier | NPS range |
|---|---|
| gold | normal(μ=45, σ=15), clipped [-100, 100] |
| silver | normal(μ=20, σ=20) |
| bronze | normal(μ=0, σ=25) |

### Monthly contract value (EUR)

Per tier:

| Tier | EUR/month range |
|---|---|
| gold | 50,000 – 500,000 (log-normal) |
| silver | 5,000 – 50,000 |
| bronze | 200 – 5,000 |

Used by `revenue_at_risk(device)` in safety constraints.

---

## Service generation

Per active or trial customer, generate 1–5 services. Distribution skewed: most customers have 1, gold tier averages 3.

```python
def services_per_customer(tier, rng):
    if tier == "gold":   return rng_choice(rng, [1,2,3,4,5], weights=[0.05,0.15,0.30,0.30,0.20])
    if tier == "silver": return rng_choice(rng, [1,2,3],     weights=[0.40,0.40,0.20])
    if tier == "bronze": return 1
```

### Service type distribution

| Type | Share |
|---|---|
| MPLS L3VPN | 30% |
| Broadband (business) | 25% |
| 5G Slice (eMBB) | 15% |
| Dedicated Internet Access | 10% |
| MPLS L2VPN | 8% |
| 5G Slice (URLLC) | 5% |
| IPsec VPN | 5% |
| 5G Slice (mMTC) | 2% |

URLLC and mMTC only assignable to enterprise (gold/silver) customers.

### Bandwidth allocation

| Type | Bandwidth range |
|---|---|
| MPLS L3VPN | 10 Mbps – 10 Gbps (log-uniform) |
| MPLS L2VPN | 100 Mbps – 10 Gbps |
| Broadband | 50 Mbps – 1 Gbps |
| DIA | 100 Mbps – 100 Gbps |
| IPsec VPN | 10 Mbps – 1 Gbps |
| 5G Slice eMBB | 100 Mbps – 1 Gbps |
| 5G Slice URLLC | 50 Mbps – 500 Mbps |
| 5G Slice mMTC | 1 Mbps – 10 Mbps |

### SLA target per service tier

| Customer tier | Availability target |
|---|---|
| gold | 99.99% (52 min/yr) |
| silver | 99.9% (8.8 hr/yr) |
| bronze | 99.5% (43.8 hr/yr) |

Latency target (round-trip):

| Service type | Latency target |
|---|---|
| MPLS L3VPN | < 50ms intra-region, < 200ms inter-region |
| DIA | < 100ms |
| 5G URLLC | < 10ms |
| 5G eMBB | < 30ms |
| Other | best-effort (not gated) |

---

## Service path assignment

Each service has a `primary_path` and optional `backup_path`. Derivation:

```python
def assign_paths(service, customer, topology):
    # Pick ingress device near customer location
    ingress = nearest_ce(customer.region, topology) \
              or nearest_sdwan_edge(customer.region, topology)

    # Pick egress device based on service type
    if service.type.startswith("5G Slice"):
        egress = nearest_upf(service.region, topology)
    elif service.type in {"MPLS L3VPN","MPLS L2VPN","IPsec VPN"}:
        egress = pick_remote_ce(customer, topology)   # customer's other site
    elif service.type == "Broadband" or service.type == "DIA":
        egress = nearest_internet_edge(service.region, topology)
    # ...

    primary = dijkstra(topology, ingress, egress, weight="isis_metric")
    backup  = suurballe(topology, ingress, egress, k=2).second  # disjoint
    return primary, backup
```

If no disjoint backup exists (small regions, limited redundancy): `backup_path = null`. Acceptable for bronze/silver; gold without backup logged as a generation warning.

### Path validity check

After assignment, validate:

- All devices on the path exist
- Path is contiguous (each consecutive pair has a link)
- No loops (no device repeated)
- Bandwidth available on each link >= service bandwidth

Failure: regenerate with different ingress/egress pick. Retry up to 3 times; if still failing, mark service `provisioning_failed` (rare).

---

## Tickets and notifications

Generated lazily — not pre-seeded. Created by:

- `tickets` row appears when a Situation is `PROMOTED` and affects a customer's service (Customer Ops Agent triggers)
- `notifications` row appears when Customer Ops Agent dispatches a customer-facing message

Generators in `bss_generator.md` cover only initial customer + service seeding.

---

## Output files

After generation, sim persists:

```
data/bss_customers.json
data/bss_services.json
```

Both serialised as canonical JSON (sorted keys) so two seeded runs produce byte-identical files. Used for reproducible test fixtures.

Postgres tables `customers`, `services` populated on sim startup from these JSONs.

---

## Determinism test

```python
def test_bss_reproducible():
    bss1 = generate_bss(seed=1337, topology=t)
    bss2 = generate_bss(seed=1337, topology=t)
    assert canonical(bss1.customers) == canonical(bss2.customers)
    assert canonical(bss1.services)  == canonical(bss2.services)
```

---

## Anonymisation guarantee

- Names never drawn from real-world brand lists, public company registries, or training corpora
- Synthetic generator chosen so collisions with real entities are unlikely; on collision discovery, generator extends the adjective/noun pool
- No real PII anywhere — addresses are stylised (`<City>, <Country>` only), no postal codes, no person names, no real phone numbers
- Email addresses synthesised: `ops@{slug(customer_name)}.example` (`example` TLD reserved per RFC 2606)
- Phone numbers synthesised in E.164 reserved prefixes (`+1-555-...`, `+44-1632-...`) per RFC 2606 / ITU reservations

No real customer data ever enters the simulator.

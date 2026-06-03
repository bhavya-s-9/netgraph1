# Sites — Full List

The complete site catalogue used by the topology generator. 50 sites total. Coordinates are real lat/lon from public city data. Weather zones use Köppen classification.

`coverage_class` (`urban` / `suburban` / `rural`) is assigned per site per `01-network_plan.md:186`. For the v1 fleet:
- **43 urban** sites — Tier-1 capitals + 5G core (all 18) and 25 of the 32 Tier-2 metros with metro population > 2 M
- **7 suburban** sites — DUB, MAN, ZUR, LIS, JNB, MTL, MEL (mid-size sprawl-pattern metros)
- **0 rural** — none of the 50 sites are rural; the rural classification applies to SD-WAN branch endpoints (`SDWAN_EDGE` role), which aren't first-class sites in this list

Persisted to `src/sim/topology/cities.py` as the canonical Python module. The `coverage_class` field is **excluded from `sites_hash()`** so audit references against the previous hash remain valid (additive change).

---

## Distribution

| Region | Tier 1 | Tier 2 | 5G core | Total |
|---|---|---|---|---|
| EMEA | 6 | 16 | 5 | 27 (54%) |
| Americas | 2 | 7 | 1 | 10 (20%) |
| APAC | 2 | 9 | 2 | 13 (26%) |
| **Total** | **10** | **32** | **8** | **50** |

5G core sites co-locate with selected Tier 1 / Tier 2 sites and are listed separately for routing purposes.

---

## Tier 1 (10 sites)

```python
TIER1_SITES = [
    {"id": "PAR", "city": "Paris",         "country": "FR", "region": "EMEA",     "lat":  48.8566, "lon":   2.3522, "weather_zone": "Cfb", "tier": 1, "timezone": "Europe/Paris"},
    {"id": "LON", "city": "London",        "country": "UK", "region": "EMEA",     "lat":  51.5074, "lon":  -0.1278, "weather_zone": "Cfb", "tier": 1, "timezone": "Europe/London"},
    {"id": "FRA", "city": "Frankfurt",     "country": "DE", "region": "EMEA",     "lat":  50.1109, "lon":   8.6821, "weather_zone": "Cfb", "tier": 1, "timezone": "Europe/Berlin"},
    {"id": "AMS", "city": "Amsterdam",     "country": "NL", "region": "EMEA",     "lat":  52.3676, "lon":   4.9041, "weather_zone": "Cfb", "tier": 1, "timezone": "Europe/Amsterdam"},
    {"id": "MAD", "city": "Madrid",        "country": "ES", "region": "EMEA",     "lat":  40.4168, "lon":  -3.7038, "weather_zone": "Csa", "tier": 1, "timezone": "Europe/Madrid"},
    {"id": "STO", "city": "Stockholm",     "country": "SE", "region": "EMEA",     "lat":  59.3293, "lon":  18.0686, "weather_zone": "Dfb", "tier": 1, "timezone": "Europe/Stockholm"},
    {"id": "NYC", "city": "New York",      "country": "US", "region": "Americas", "lat":  40.7128, "lon": -74.0060, "weather_zone": "Cfa", "tier": 1, "timezone": "America/New_York"},
    {"id": "SFO", "city": "San Francisco", "country": "US", "region": "Americas", "lat":  37.7749, "lon":-122.4194, "weather_zone": "Csb", "tier": 1, "timezone": "America/Los_Angeles"},
    {"id": "TYO", "city": "Tokyo",         "country": "JP", "region": "APAC",     "lat":  35.6762, "lon": 139.6503, "weather_zone": "Cfa", "tier": 1, "timezone": "Asia/Tokyo"},
    {"id": "SIN", "city": "Singapore",     "country": "SG", "region": "APAC",     "lat":   1.3521, "lon": 103.8198, "weather_zone": "Af",  "tier": 1, "timezone": "Asia/Singapore"},
]
```

---

## Tier 2 (32 sites)

```python
TIER2_SITES = [
    # EMEA (16)
    {"id": "MIL", "city": "Milan",         "country": "IT", "region": "EMEA", "lat": 45.4642, "lon":   9.1900, "weather_zone": "Cfa", "tier": 2, "timezone": "Europe/Rome"},
    {"id": "ROM", "city": "Rome",          "country": "IT", "region": "EMEA", "lat": 41.9028, "lon":  12.4964, "weather_zone": "Csa", "tier": 2, "timezone": "Europe/Rome"},
    {"id": "BAR", "city": "Barcelona",     "country": "ES", "region": "EMEA", "lat": 41.3851, "lon":   2.1734, "weather_zone": "Csa", "tier": 2, "timezone": "Europe/Madrid"},
    {"id": "DUB", "city": "Dublin",        "country": "IE", "region": "EMEA", "lat": 53.3498, "lon":  -6.2603, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/Dublin"},
    {"id": "MAN", "city": "Manchester",    "country": "UK", "region": "EMEA", "lat": 53.4808, "lon":  -2.2426, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/London"},
    {"id": "MUN", "city": "Munich",        "country": "DE", "region": "EMEA", "lat": 48.1351, "lon":  11.5820, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/Berlin"},
    {"id": "HAM", "city": "Hamburg",       "country": "DE", "region": "EMEA", "lat": 53.5511, "lon":   9.9937, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/Berlin"},
    {"id": "WAW", "city": "Warsaw",        "country": "PL", "region": "EMEA", "lat": 52.2297, "lon":  21.0122, "weather_zone": "Dfb", "tier": 2, "timezone": "Europe/Warsaw"},
    {"id": "VIE", "city": "Vienna",        "country": "AT", "region": "EMEA", "lat": 48.2082, "lon":  16.3738, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/Vienna"},
    {"id": "BRU", "city": "Brussels",      "country": "BE", "region": "EMEA", "lat": 50.8503, "lon":   4.3517, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/Brussels"},
    {"id": "ZUR", "city": "Zurich",        "country": "CH", "region": "EMEA", "lat": 47.3769, "lon":   8.5417, "weather_zone": "Cfb", "tier": 2, "timezone": "Europe/Zurich"},
    {"id": "LIS", "city": "Lisbon",        "country": "PT", "region": "EMEA", "lat": 38.7223, "lon":  -9.1393, "weather_zone": "Csa", "tier": 2, "timezone": "Europe/Lisbon"},
    {"id": "IST", "city": "Istanbul",      "country": "TR", "region": "EMEA", "lat": 41.0082, "lon":  28.9784, "weather_zone": "Csa", "tier": 2, "timezone": "Europe/Istanbul"},
    {"id": "DXB", "city": "Dubai",         "country": "AE", "region": "EMEA", "lat": 25.2048, "lon":  55.2708, "weather_zone": "BWh", "tier": 2, "timezone": "Asia/Dubai"},
    {"id": "JNB", "city": "Johannesburg",  "country": "ZA", "region": "EMEA", "lat":-26.2041, "lon":  28.0473, "weather_zone": "Cwb", "tier": 2, "timezone": "Africa/Johannesburg"},
    {"id": "CAI", "city": "Cairo",         "country": "EG", "region": "EMEA", "lat": 30.0444, "lon":  31.2357, "weather_zone": "BWh", "tier": 2, "timezone": "Africa/Cairo"},
    # Americas (7)
    {"id": "TOR", "city": "Toronto",       "country": "CA", "region": "Americas", "lat": 43.6532, "lon": -79.3832, "weather_zone": "Dfb", "tier": 2, "timezone": "America/Toronto"},
    {"id": "MTL", "city": "Montreal",      "country": "CA", "region": "Americas", "lat": 45.5017, "lon": -73.5673, "weather_zone": "Dfb", "tier": 2, "timezone": "America/Montreal"},
    {"id": "CHI", "city": "Chicago",       "country": "US", "region": "Americas", "lat": 41.8781, "lon": -87.6298, "weather_zone": "Dfa", "tier": 2, "timezone": "America/Chicago"},
    {"id": "LAX", "city": "Los Angeles",   "country": "US", "region": "Americas", "lat": 34.0522, "lon":-118.2437, "weather_zone": "Csb", "tier": 2, "timezone": "America/Los_Angeles"},
    {"id": "MIA", "city": "Miami",         "country": "US", "region": "Americas", "lat": 25.7617, "lon": -80.1918, "weather_zone": "Am",  "tier": 2, "timezone": "America/New_York"},
    {"id": "ATL", "city": "Atlanta",       "country": "US", "region": "Americas", "lat": 33.7490, "lon": -84.3880, "weather_zone": "Cfa", "tier": 2, "timezone": "America/New_York"},
    {"id": "SAO", "city": "São Paulo",     "country": "BR", "region": "Americas", "lat":-23.5505, "lon": -46.6333, "weather_zone": "Cfa", "tier": 2, "timezone": "America/Sao_Paulo"},
    # APAC (9)
    {"id": "HKG", "city": "Hong Kong",     "country": "HK", "region": "APAC", "lat": 22.3193, "lon": 114.1694, "weather_zone": "Cwa", "tier": 2, "timezone": "Asia/Hong_Kong"},
    {"id": "SEL", "city": "Seoul",         "country": "KR", "region": "APAC", "lat": 37.5665, "lon": 126.9780, "weather_zone": "Dwa", "tier": 2, "timezone": "Asia/Seoul"},
    {"id": "SHA", "city": "Shanghai",      "country": "CN", "region": "APAC", "lat": 31.2304, "lon": 121.4737, "weather_zone": "Cfa", "tier": 2, "timezone": "Asia/Shanghai"},
    {"id": "BJG", "city": "Beijing",       "country": "CN", "region": "APAC", "lat": 39.9042, "lon": 116.4074, "weather_zone": "Dwa", "tier": 2, "timezone": "Asia/Shanghai"},
    {"id": "OSA", "city": "Osaka",         "country": "JP", "region": "APAC", "lat": 34.6937, "lon": 135.5023, "weather_zone": "Cfa", "tier": 2, "timezone": "Asia/Tokyo"},
    {"id": "BOM", "city": "Mumbai",        "country": "IN", "region": "APAC", "lat": 19.0760, "lon":  72.8777, "weather_zone": "Am",  "tier": 2, "timezone": "Asia/Kolkata"},
    {"id": "DEL", "city": "Delhi",         "country": "IN", "region": "APAC", "lat": 28.6139, "lon":  77.2090, "weather_zone": "BSh", "tier": 2, "timezone": "Asia/Kolkata"},
    {"id": "BKK", "city": "Bangkok",       "country": "TH", "region": "APAC", "lat": 13.7563, "lon": 100.5018, "weather_zone": "Aw",  "tier": 2, "timezone": "Asia/Bangkok"},
    {"id": "MEL", "city": "Melbourne",     "country": "AU", "region": "APAC", "lat":-37.8136, "lon": 144.9631, "weather_zone": "Cfb", "tier": 2, "timezone": "Australia/Melbourne"},
]
```

(Sydney is moved from `_OPTIONAL` into Tier 2 if needed; current canonical list at 32 above.)

---

## 5G core (8 sites)

5G core sites co-locate with selected backbone or metro sites. Hostname prefix is `5G-<site_id>` to distinguish them in the topology.

```python
FIVEG_CORE_SITES = [
    {"id": "5G-PAR", "co_located_with": "PAR", "lat": 48.8566, "lon":   2.3522, "weather_zone": "Cfb", "tier": "5g_core", "timezone": "Europe/Paris"},
    {"id": "5G-LON", "co_located_with": "LON", "lat": 51.5074, "lon":  -0.1278, "weather_zone": "Cfb", "tier": "5g_core", "timezone": "Europe/London"},
    {"id": "5G-FRA", "co_located_with": "FRA", "lat": 50.1109, "lon":   8.6821, "weather_zone": "Cfb", "tier": "5g_core", "timezone": "Europe/Berlin"},
    {"id": "5G-AMS", "co_located_with": "AMS", "lat": 52.3676, "lon":   4.9041, "weather_zone": "Cfb", "tier": "5g_core", "timezone": "Europe/Amsterdam"},
    {"id": "5G-MAD", "co_located_with": "MAD", "lat": 40.4168, "lon":  -3.7038, "weather_zone": "Csa", "tier": "5g_core", "timezone": "Europe/Madrid"},
    {"id": "5G-NYC", "co_located_with": "NYC", "lat": 40.7128, "lon": -74.0060, "weather_zone": "Cfa", "tier": "5g_core", "timezone": "America/New_York"},
    {"id": "5G-TYO", "co_located_with": "TYO", "lat": 35.6762, "lon": 139.6503, "weather_zone": "Cfa", "tier": "5g_core", "timezone": "Asia/Tokyo"},
    {"id": "5G-SIN", "co_located_with": "SIN", "lat":  1.3521, "lon": 103.8198, "weather_zone": "Af",  "tier": "5g_core", "timezone": "Asia/Singapore"},
]
```

---

## Köppen weather zones (reference)

| Code | Description | Operator impact |
|---|---|---|
| `Af` | Tropical rainforest | High humidity; cooling stress; cable corrosion |
| `Am` | Tropical monsoon | Heavy rain seasons; potential fibre infiltration |
| `Aw` | Tropical savanna | Wet/dry seasons |
| `BSh` | Hot semi-arid | Dust ingress; thermal stress |
| `BWh` | Hot desert | Severe thermal stress; cooling-system load |
| `Cfa` | Humid subtropical | Hot summers; storm damage seasonal |
| `Cfb` | Temperate oceanic | Mild; minimal weather stress |
| `Csa` | Mediterranean hot | Wildfire risk; summer thermal load |
| `Csb` | Mediterranean cool | Mild; rare extreme events |
| `Cwa` | Humid subtropical (dry winter) | Monsoon impact |
| `Cwb` | Subtropical highland | Mild; wet summers |
| `Dfa` | Hot-summer humid continental | Cold winters; ice on aerials |
| `Dfb` | Warm-summer humid continental | Cold winters; thermal cycling |
| `Dwa` | Cold-winter humid continental | Severe cold; battery/equipment derating |

Used by enrichment service when joined to alarms — e.g. `dwdm_wavelength_drift` correlated with extreme thermal cycling zones, `roadm_optical_loss` correlated with high-humidity zones, etc.

---

## Tier rules

- Each Tier 1 site connects to its K=3 geographically nearest Tier 1 siblings via great-circle distance
- Each Tier 1 connects to at least one site in every other region (geographic diversity)
- Each Tier 2 site dual-homes to its 2 nearest Tier 1 sites
- Each 5G core site connects to its parent backbone site's P routers
- Internal site mesh per `01-topology_algorithms.md`

---

## Reproducibility

`SITES` list is the canonical source. The generator hashes the full ordered list:

```python
SITES_HASH = sha256(json.dumps(TIER1_SITES + TIER2_SITES + FIVEG_CORE_SITES, sort_keys=True).encode()).hexdigest()
```

`SITES_HASH` recorded with every topology generation in `topology_versions.manifest_hash` so subsequent regenerations are byte-comparable.

---

## Adding a new site

1. Append entry to relevant tier list with: id (3-letter unique), city, country, region, lat, lon, weather_zone, tier, timezone
2. Update tests: `test_sites_reproducible.py` parametrised over the list
3. ADR if the addition shifts tier balance materially
4. Regenerate topology: `python -m sim.topology.generate_manifest --seed 1337`

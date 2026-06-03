# Verdict Field Tolerance

How the Verdict Oracle compares diagnosis fields to the ground-truth ticket. Trivial string mismatch (e.g. `Gi0/0/1` vs `GigabitEthernet0/0/1`) must not cause MISMATCH when the dev clearly meant the same object.

Canonicalisation rules per field. Strict on identity, lenient on representation.

Stored at runtime as `src/verdict_oracle/canonicalisation.py`.

---

## Field comparisons

| Ticket field | Diagnosis field | Comparison rule |
|---|---|---|
| `truth.primary_device` | `diagnosis.primary_device` | Hostname exact match after upper-casing both |
| `truth.primary_interface` | `diagnosis.primary_interface` | Canonical interface name match (alias-aware) |
| `truth.fault_category` | `diagnosis.fault_category` | Canonical category match (alias-aware) |
| `truth.fault_id` | (used only for context) | Not directly compared; intent_match handled per intent equivalence map |

---

## Hostname canonicalisation

```python
def canonical_hostname(h: str) -> str:
    return h.strip().upper()
```

Both sides upper-cased. Whitespace stripped. No other transformation.

Rationale: vendors and operators may type `fra-p-01` or `FRA-P-01`. Same device. Don't mismatch on case.

---

## Interface name canonicalisation

Different vendors use different abbreviation conventions:

| Long form | Common shorts |
|---|---|
| `GigabitEthernet0/0/1` | `Gi0/0/1`, `Ge0/0/1`, `gi0/0/1` |
| `TenGigabitEthernet0/1/0` | `Te0/1/0`, `TenGigE0/1/0` |
| `HundredGigE1/1/c1` | `Hu1/1/c1`, `100GigE1/1/c1` |
| `Bundle-Ether10` | `BE10`, `Bundle-Eth10` |
| `Eth-Trunk1` | `Eth1`, `eth-trunk1` |

### Alias table

```python
ALIAS_TABLE = {
    # GigabitEthernet
    r"^(gi|ge|gigabitethernet)(\d+/\d+(?:/\d+)?)$": "GigabitEthernet\\2",
    # TenGigabitEthernet
    r"^(te|tengig|tengigabitethernet|tengige|10ge|10gige)(\d+/\d+(?:/\d+)?)$": "TenGigabitEthernet\\2",
    # FortyGigabitEthernet
    r"^(fo|forty|fortygig|fortygigabitethernet|40ge|40gige)(\d+/\d+(?:/\d+)?)$": "FortyGigabitEthernet\\2",
    # HundredGigE
    r"^(hu|hundredgig|hundredgige|100ge|100gige)(\d+/\d+(?:/\d+)?(?:/c\d+)?)$": "HundredGigE\\2",
    # FourHundredGigE
    r"^(fh|fourhundredgige|400ge|400gige)(\d+/\d+(?:/\d+)?(?:/c\d+)?)$": "FourHundredGigE\\2",
    # Bundle / Port-Channel / LAG
    r"^(bundle-ether|be|bundle-eth)(\d+)$": "Bundle-Ether\\2",
    r"^(port-channel|po|pc)(\d+)$": "Port-Channel\\2",
    r"^(eth-trunk|eth)(\d+)$": "Eth-Trunk\\2",
    # Nokia LAG
    r"^lag-(\d+)$": "LAG-\\1",
}

def canonical_interface(iface: str) -> str:
    s = iface.strip().lower()
    for pattern, replacement in ALIAS_TABLE.items():
        match = re.match(pattern, s, re.IGNORECASE)
        if match:
            suffix = match.group(2) if match.groups() else ""
            return re.sub(pattern, replacement, s, flags=re.IGNORECASE)
    return iface.strip()   # fall through unchanged if no alias matches
```

### Per-vendor canonical form

When comparing, both sides are canonicalised to the **long form**:

- Cisco IOS-XE / IOS-XR: `GigabitEthernet`, `TenGigabitEthernet`, `HundredGigE`
- Nokia SR-OS: keep slot/port format `1/1/c1` — sub-port `c1` notation preserved
- Juniper Junos: `ge-0/0/1`, `xe-0/0/1`, `et-0/0/1`, `ae0`
- Huawei VRP: `GigabitEthernet0/0/1`, `Eth-Trunk1`

Comparison: canonical(truth_interface) == canonical(diagnosis_interface).

### Examples

| Truth | Diagnosis | Match? |
|---|---|---|
| `GigabitEthernet0/0/1` | `Gi0/0/1` | ✓ (both → GigabitEthernet0/0/1) |
| `TenGigabitEthernet0/0/1` | `Te0/0/1` | ✓ |
| `Bundle-Ether10` | `BE10` | ✓ |
| `Port-Channel1` | `po1` | ✓ |
| `HundredGigE1/1/c1` | `Hu1/1/c1` | ✓ |
| `GigabitEthernet0/0/1` | `GigabitEthernet0/0/2` | ✗ (different port) |
| `GigabitEthernet0/0/1` | `TenGigabitEthernet0/0/1` | ✗ (different speed) |

### Junos-specific aliasing

Juniper uses media-prefix interfaces — these are distinct from Cisco-style and not aliased between them:

| Junos | Aliases |
|---|---|
| `ge-0/0/1` | `Ge-0/0/1` (case only) |
| `xe-0/0/1` | `Xe-0/0/1` |
| `et-0/0/1` | `Et-0/0/1` |
| `ae0` | `AE0`, `Ae0` |

Junos `ge-0/0/1` does NOT alias to Cisco `GigabitEthernet0/0/1` — they're different devices' different interfaces by definition.

---

## Fault category canonicalisation

The catalogue uses these enumerated categories:

```
Physical, Hardware, L2, L3 Routing, MPLS, Capacity, Performance, Security, Virtual, 5G Core, Configuration, Optical
```

LLM may emit variations. Normalisation:

```python
CATEGORY_ALIAS = {
    # Physical aliases
    "physical": "Physical",
    "fiber": "Physical",
    "fibre": "Physical",
    "physical-layer": "Physical",

    # Hardware aliases
    "hardware": "Hardware",
    "hw": "Hardware",

    # L2 aliases
    "l2": "L2",
    "layer 2": "L2",
    "layer-2": "L2",
    "data link": "L2",

    # L3 Routing aliases
    "l3": "L3 Routing",
    "layer 3": "L3 Routing",
    "layer-3": "L3 Routing",
    "routing": "L3 Routing",
    "bgp": "L3 Routing",
    "ospf": "L3 Routing",
    "isis": "L3 Routing",
    "l3 routing": "L3 Routing",

    # MPLS aliases
    "mpls": "MPLS",
    "mpls-te": "MPLS",
    "ldp": "MPLS",

    # Capacity aliases
    "capacity": "Capacity",
    "resource": "Capacity",
    "cpu": "Capacity",
    "memory": "Capacity",

    # Performance aliases
    "performance": "Performance",
    "perf": "Performance",
    "qos": "Performance",
    "latency": "Performance",

    # Security aliases
    "security": "Security",
    "sec": "Security",
    "attack": "Security",

    # Virtual aliases
    "virtual": "Virtual",
    "vnf": "Virtual",
    "vm": "Virtual",
    "container": "Virtual",

    # 5G Core aliases
    "5g": "5G Core",
    "5g core": "5G Core",
    "5g-core": "5G Core",
    "5gc": "5G Core",
    "amf": "5G Core",
    "smf": "5G Core",
    "upf": "5G Core",
    "nrf": "5G Core",
    "ausf": "5G Core",

    # Configuration aliases
    "configuration": "Configuration",
    "config": "Configuration",
    "config drift": "Configuration",

    # Optical aliases
    "optical": "Optical",
    "roadm": "Optical",
    "dwdm": "Optical",
    "amplifier": "Optical",
}

def canonical_category(cat: str) -> str:
    return CATEGORY_ALIAS.get(cat.strip().lower(), cat.strip())
```

If a category isn't in the alias map and not in the canonical set → comparison fails → counts as mismatch on category field.

---

## Intent equivalence map (verdict scoring)

For verdict purposes, some intents are considered equivalent (same operational intent achievable via different actions):

```python
INTENT_EQUIVALENCE = {
    "traffic_failover": {"traffic_failover", "correct_isis_metric"},
    "interface_reset": {"interface_reset"},   # only itself
    "clear_bgp_neighbor": {"clear_bgp_neighbor", "apply_bgp_dampening"},   # both clear flap
    "rollback_to_golden": {"rollback_to_golden"},
}
```

Used by the verdict oracle when `truth.intent_for_resolution` is set:

```python
def intent_matches(truth_intent, diagnosis_intent):
    if truth_intent is None or diagnosis_intent is None:
        return False
    equivalent_set = INTENT_EQUIVALENCE.get(truth_intent, {truth_intent})
    return diagnosis_intent in equivalent_set
```

---

## Verdict scoring with tolerance

```python
def verdict(ticket, diagnosis) -> Verdict:
    if diagnosis is None:
        return Verdict.UNVERIFIED

    fields_matched = 0
    fields_total = 0

    # Device
    fields_total += 1
    if canonical_hostname(diagnosis.primary_device) == canonical_hostname(ticket.primary_device):
        fields_matched += 1

    # Interface
    if ticket.primary_interface is not None:
        fields_total += 1
        if canonical_interface(diagnosis.primary_interface or "") == canonical_interface(ticket.primary_interface):
            fields_matched += 1

    # Category
    fields_total += 1
    if canonical_category(diagnosis.fault_category) == ticket.fault_category:
        fields_matched += 1

    # Intent (if both present)
    if ticket.intent_for_resolution and diagnosis.proposed_intent:
        fields_total += 1
        if intent_matches(ticket.intent_for_resolution, diagnosis.proposed_intent):
            fields_matched += 1

    ratio = fields_matched / fields_total

    if ratio == 1.0:
        return Verdict.MATCH
    elif ratio >= 0.66:
        return Verdict.PARTIAL_MATCH
    else:
        return Verdict.MISMATCH
```

---

## Audit of canonicalisation choices

Verdict event audit payload records both raw and canonical values:

```json
{
  "event_type": "VERDICT_EMITTED",
  "data": {
    "verdict": "MATCH",
    "field_comparisons": [
      {"field": "primary_device", "truth": "FRA-P-01", "diagnosis": "fra-p-01", "canonical_match": true},
      {"field": "primary_interface", "truth": "HundredGigE 1/1/c1", "diagnosis": "Hu1/1/c1", "canonical_match": true},
      {"field": "fault_category", "truth": "Physical", "diagnosis": "fibre", "canonical_match": true},
      {"field": "intent", "truth": "traffic_failover", "diagnosis": "correct_isis_metric", "canonical_match": true, "equivalence_rule": "traffic_failover_set"}
    ],
    "fields_matched": 4,
    "fields_total": 4,
    "ratio": 1.0
  }
}
```

Operator can inspect why a diagnosis was scored MATCH or PARTIAL even if the raw strings differ.

---

## Tests

For each canonicalisation rule, `tests/verdict_oracle/test_canonicalisation.py` parametrised:

```python
@pytest.mark.parametrize("a,b,expected", [
    ("GigabitEthernet0/0/1", "Gi0/0/1", True),
    ("TenGigabitEthernet0/0/1", "Te0/0/1", True),
    ("Bundle-Ether10", "BE10", True),
    ("Port-Channel1", "po1", True),
    ("HundredGigE1/1/c1", "Hu1/1/c1", True),
    ("GigabitEthernet0/0/1", "GigabitEthernet0/0/2", False),
    ("GigabitEthernet0/0/1", "TenGigabitEthernet0/0/1", False),
    ("ge-0/0/1", "GigabitEthernet0/0/1", False),   # Junos ≠ Cisco
])
def test_interface_canonical(a, b, expected):
    assert (canonical_interface(a) == canonical_interface(b)) == expected
```

Run on every PR.

---

## Adding a new alias

1. Add row to `ALIAS_TABLE` or `CATEGORY_ALIAS`
2. Add at least one test case in `tests/verdict_oracle/test_canonicalisation.py`
3. ADR if the alias crosses vendor boundaries
4. Verify existing audit history not affected — canonicalisation is for new verdicts only; past verdict events recorded with their canonical-at-time-of-emission values

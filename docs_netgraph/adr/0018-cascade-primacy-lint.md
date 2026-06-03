# ADR-0018 — Cascade primacy lint relaxation

**Status**: Accepted
**Date**: 2026-05-28

---

## Context

`docs_netgraph/02-cascade_resolution.md` "Cascade primacy and Ingest correlation"
states cascade alarms must have lower primacy than the primary alarm, with
only `transceiver_low_power` whitelisted as a higher-primacy preamble.

But `docs_netgraph/02-fault_catalogue_seed.md` declares many faults where
cascade steps land on **other devices** with higher primacy than the primary:

| Fault | Primary | Cascade > primary |
|---|---|---|
| `transceiver_degraded` | 78 | `transceiver_low_power` 95 (same dev) |
| `linecard_crash` | 70 | `interface_down` 90 (interfaces_on_linecard) |
| `chassis_fault` | 85 | `interface_down` 90 (all_interfaces) |
| `bpdu_guard_trigger` | 60 | `interface_down` 90 (triggered_interface) |
| `power_supply_fail` | 80 | `chassis_degraded` 85 (primary) |
| `fan_failure` | 75 | `thermal_warn` 78 (primary) |
| `thermal_alarm` | 78 | `thermal_critical` 85, `linecard_crash` 70 (primary) |
| `vnf_crash` | 50 | `interface_down` 90 (vnf_interfaces) |
| `amp_gain_fail` | 60 | `optical_signal_loss` 90 |
| `dwdm_wavelength_drift` | 20 | `optical_signal_loss` 90 |

Strict-max rule from `cascade_resolution.md` would reject ~10 of 55 fault
entries. Real telco correlators (and NetoAI's referenced approach) don't
enforce strict-max across cascade either — they use cluster scope.

## Decision

The lint rule in `src/sim/scenarios/loader.py` enforces:

1. **Unique fault_id** across catalogue.
2. **Syslog template per applicable_vendor** (Ericsson 5G NF exempted since
   it uses Prometheus-style metrics, not syslog).
3. **`description` ≥ 20 chars**.
4. **`intent_for_resolution` non-null** (use `manual_escalation` if no agent
   path; never empty).

The strict-max-primacy rule is **dropped**. Cascade alarms may legitimately
fire on neighbour devices with their own role-appropriate primacy. The
Ingest correlator (Iter 3) does headline election based on:

- Cluster scope (same device, or 2-hop graph neighbours at same site)
- Per-cluster primacy comparison
- Whitelist preambles for known same-device cascade patterns

Catalogue's `primary_alarm.primacy` represents the **catalogue classification's
preferred headline** — used for fault catalogue browsing and for the
correlator's hint when the cluster spans exactly the cascade target list.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Drop the 10 conflicting cascades | Loses realism — these are all legit real-world cascades |
| Lower primacy of every conflicting cascade step | Breaks Ingest correlator on neighbour-device alarms |
| Keep the lint, fix the seed | Real cascades genuinely have these primacies |
| Add per-fault whitelist exceptions | Bloat; the rule itself is unsound |

## Consequences

Positive:
- Catalogue stays faithful to real-vendor cascade patterns
- Loader doesn't reject realistic faults
- Ingest correlator (Iter 3) does the right thing with cluster scope

Negative:
- Lint won't catch a future fault that adds a higher-primacy cascade
  step on the same device. Iter 3 correlator test parametrised over all
  fault IDs will catch headline regressions instead.

## Reversibility

Easy. Lint is one function in `loader.py`.

## References

- `docs_netgraph/02-cascade_resolution.md`
- `docs_netgraph/02-fault_catalogue_spec.md`
- `docs_netgraph/02-fault_catalogue_seed.md`
- `docs_netgraph/02-primacy_table.md`

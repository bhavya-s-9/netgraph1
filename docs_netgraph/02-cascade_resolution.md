# Cascade Resolution

How fault propagation rules turn symbolic targets like `"bgp_peers"` into concrete device lists, and how the cascade is scheduled in time.

---

## Fault template recap

A fault catalogue entry declares a cascade:

```yaml
fault_id: fiber_cut
primary_alarm: { type: interface_down, target: primary }
cascade:
  - { delay_ms: 100, alarm: transceiver_low_power, target: primary }
  - { delay_ms: 500, alarm: bgp_lost,              target: bgp_peers }
  - { delay_ms: 800, alarm: ospf_dead,             target: ospf_neighbors }
  - { delay_ms: 1200,alarm: isis_dead,             target: isis_neighbors }
```

`target` is a symbolic selector. The cascade resolver expands each selector into a concrete device + interface list at injection time.

---

## Symbolic targets

| Selector | Resolves to |
|---|---|
| `primary` | The target device + interface from the injection request |
| `bgp_peers` | All BGP neighbours of the primary device |
| `bgp_peers_over_link` | BGP neighbours that route over the affected interface only |
| `ospf_neighbors` | All OSPF neighbours of the primary device |
| `ospf_neighbors_on_interface` | OSPF neighbours reachable over the affected interface |
| `isis_neighbors` | All ISIS neighbours of the primary device |
| `isis_neighbors_on_interface` | ISIS neighbours over the affected interface |
| `ldp_peers` | LDP peers of the primary device |
| `lsp_head_ends` | Devices whose LSPs traverse the affected interface |
| `mpls_traversing_devices` | Any device whose label-switched paths include the primary device |
| `same_site` | All devices at the same site as primary |
| `connected` | Direct graph neighbours (any link type) |
| `connected[N]` | Graph neighbours within N hops |
| `services_traversing` | Devices on the primary path of any service that includes primary |
| `customers_affected` | Customer endpoints whose primary path includes primary |
| `chassis_linecards` | Other line cards on the same chassis as the affected interface |
| `co_routed_lsps` | LSPs sharing the affected link |
| `slice_members` | NFs that belong to the same network slice as primary |

---

## Resolver function

```python
def resolve_targets(selector: str, primary: DeviceInterface, twin: TwinClient) -> list[DeviceInterface]:
    if selector == "primary":
        return [primary]

    if selector == "bgp_peers":
        return [
            DeviceInterface(device=n.peer_device, interface=n.peer_interface)
            for n in twin.bgp_neighbors(primary.device)
        ]

    if selector == "bgp_peers_over_link":
        return [
            DeviceInterface(device=n.peer_device, interface=n.peer_interface)
            for n in twin.bgp_neighbors(primary.device)
            if n.local_interface == primary.interface
        ]

    if selector == "ospf_neighbors_on_interface":
        return [
            DeviceInterface(device=n.peer_device, interface=n.peer_interface)
            for n in twin.ospf_neighbors(primary.device)
            if n.local_interface == primary.interface
        ]

    if selector.startswith("connected["):
        n = int(selector[len("connected["):-1])
        return twin.neighbours(primary.device, depth=n)

    if selector == "services_traversing":
        services = twin.services_through(primary.device)
        return [DeviceInterface(device=d, interface=None)
                for s in services for d in s.primary_path
                if d != primary.device]

    if selector == "slice_members":
        return twin.nf_slice_peers(primary.device)

    # ...continues for all selectors
    raise UnknownSelectorError(selector)
```

Resolution is deterministic per `(primary, twin state)`. The same fault injected at the same primary against the same topology produces the identical cascade target set.

---

## Cascade scheduler

Each cascade step is scheduled relative to injection time (`t0`):

```python
async def execute_cascade(fault: Fault, primary: DeviceInterface, twin: TwinClient, emitter: TelemetryEmitter):
    t0 = monotonic()
    # primary alarm fires immediately
    await emitter.fire(primary, fault.primary_alarm, at=t0)
    # schedule cascade steps
    tasks = []
    for step in fault.cascade:
        target_list = resolve_targets(step.target, primary, twin)
        for target in target_list:
            tasks.append(schedule(emitter.fire, target, step.alarm, at=t0 + step.delay_ms/1000))
    await gather(tasks)
```

`schedule` uses an `asyncio.call_later`. Delays are wall-clock; no time dilation.

---

## Detection mechanism assumptions

**Sub-second cascade timing in the catalogue assumes BFD (Bidirectional Forwarding Detection, RFC 5880) is enabled on the relevant interfaces.** Tier-1 backbone and core 5G transit links are assumed BFD-enabled by default; metro PE-CE and access links are not.

Without BFD, protocol adjacency loss timing follows native hold timers:

| Protocol | Default hold timer (no BFD) | With BFD enabled |
|---|---|---|
| BGP | 90 seconds | 200-500 ms |
| OSPF | 40 seconds (dead interval) | 200-500 ms |
| ISIS L1 | 30 seconds | 200-500 ms |
| ISIS L2 | 30 seconds | 200-500 ms |
| LDP | 15 seconds (keepalive) | n/a (LDP doesn't integrate with BFD typically) |
| RSVP-TE | 30 seconds (refresh) | n/a |
| BGP keepalive on full-table peer with CPU starvation | 90 seconds + queue lag | n/a (BFD doesn't help here) |

### Per-device BFD flag

Device records in the topology carry a boolean `bfd_enabled`:

```python
device.bfd_enabled = (
    device.role == "P" or                           # backbone P routers default-on
    device.role == "RR" or                          # route reflectors default-on
    (device.role == "PE" and device.tier == 1) or   # tier-1 PE on backbone
    device.role in ("AMF", "SMF", "UPF")            # 5G core internal links
)
```

CE, AGG_SW, branch SD-WAN edges default to `bfd_enabled = false`.

### Cascade timing override per device

When a cascade fires on a device without BFD, the scheduler applies the realistic hold-timer delay instead of the catalogue's sub-second value:

```python
def adjust_cascade_delay(step, target_device):
    if step.alarm in BFD_DETECTED_ALARMS and not target_device.bfd_enabled:
        return HOLD_TIMER_DELAYS[step.alarm]   # e.g. 90000 ms for bgp_lost
    return step.delay_ms

BFD_DETECTED_ALARMS = {"bgp_lost", "ospf_dead", "isis_dead"}
HOLD_TIMER_DELAYS = {"bgp_lost": 90000, "ospf_dead": 40000, "isis_dead": 30000}
```

Catalogue timing values represent the **BFD-enabled fast-detection** case. Non-BFD timing is computed at cascade execution time per the table above.

This makes the simulator reflect real operational diversity — backbone faults appear "fast", access faults appear "slow".

---

## Timing model under load

Cascade scheduling is best-effort. Under high CPU pressure on the sim process, individual fires may delay by up to 50ms beyond their scheduled time. The scheduler logs a `cascade_drift_ms` metric per fire.

| Load condition | Expected drift |
|---|---|
| Sim idle (< 1000 ev/s) | < 5 ms |
| Sim baseline (1000–5000 ev/s) | < 20 ms |
| Sim peak (~10000 ev/s) | < 50 ms |
| Sim overloaded (> 10000 ev/s) | bounded by emitter queue depth; cascades shed; WARN emitted |

Drift never breaks ordering within a single cascade — a later step always fires after the earlier step on the same target.

---

## Cascade depth limits

To prevent runaway cascades:

| Limit | Default |
|---|---|
| `max_cascade_targets_per_step` | 200 |
| `max_total_cascade_targets` | 1000 |
| `max_cascade_depth_hops` | 3 |

If a selector resolves to more devices than the per-step limit, the resolver samples the top-N by graph-distance from primary (deterministic via stable sort by hostname).

Sampling is recorded in the cascade event log so the operator (and Ingest) sees: `cascade_sampled: true, sampled_n: 200, of_total: 4521`.

---

## Recovery cascades

When a fault is cleared, recovery telemetry follows the inverse cascade:

```yaml
recovery_cascade:
  - { delay_ms: 0,    alarm: interface_up,             target: primary }
  - { delay_ms: 500,  alarm: bgp_session_established,  target: bgp_peers }
  - { delay_ms: 800,  alarm: ospf_adjacency_up,        target: ospf_neighbors }
```

Recovery cascade is symmetric: same target resolver, opposite alarms. Default recovery delays inherited from cascade delays unless overridden.

---

## Cascade primacy and Ingest correlation

The cascade structure determines what the Ingest correlator sees:

- Primary alarm typically has the highest primacy on the *primary device* (e.g. `interface_down` primacy 90)
- Cascade alarms on the same device often have lower primacy (e.g. recovery beacons)
- Cascade alarms on **neighbour devices** may have higher primacy than the catalogue's primary — that is realistic (e.g. `interface_down` on a neighbour port fires at primacy 90 even though our fault's primary is `chassis_fault` at 85)

> **Lint relaxation per [ADR-0018](adr/0018-cascade-primacy-lint.md)**: the original strict-max rule (cascade primacy strictly < primary primacy) was **dropped**. Real telco correlators do not enforce strict-max because legitimate cross-device cascades violate it (linecard crash → interface down on dependent ports; PSU fail → chassis degraded; etc). The loader lint now enforces a narrower set of checks (unique fault_id, syslog template per applicable vendor, description ≥ 20 chars, intent_for_resolution non-null). Headline election lives in the Ingest correlator (Iter 3) and uses **cluster scope + per-cluster primacy comparison**, not a catalogue-level invariant.

The catalogue's `primary_alarm.primacy` represents the **classification's preferred headline** — used for fault browsing and as a hint to the correlator when the cluster spans exactly the cascade target list. See [02-fault_catalogue_seed.md](02-fault_catalogue_seed.md) for the per-fault breakdown.

---

## Worked example: fiber_cut on FRA-P-01 / HundredGigE 1/1/c1

```
t = 0 ms       fire (FRA-P-01, HundredGigE 1/1/c1, interface_down)            [primary, primacy 90]
t = 100 ms     fire (FRA-P-01, HundredGigE 1/1/c1, transceiver_low_power)     [primary, primacy 95]
t = 500 ms     resolve bgp_peers(FRA-P-01) → [(MUC-P-02, ...), (NYC-P-01, ...)]
               fire (MUC-P-02, ..., bgp_lost)                                  [primacy 30]
               fire (NYC-P-01, ..., bgp_lost)                                  [primacy 30]
t = 800 ms     resolve ospf_neighbors → fire ospf_dead on each
t = 1200 ms    resolve isis_neighbors → fire isis_dead on each
```

Ingest sees ~6 alarms within 1.5 seconds. Correlator clusters them (`same device or 2-hop neighbour, same site or graph-adjacent`). Promotes `interface_down` (primacy 90 wins over `bgp_lost` 30 and `ospf_dead` 50; `transceiver_low_power` 95 normally wins but the catalogue whitelist treats it as evidence not headline for fiber-cut category). Headline: `FRA-P-01 HundredGigE 1/1/c1 interface_down`.

---

## Testing

For each fault in the catalogue:

1. Inject at a fixed device on a fixed-seed topology
2. Capture all emitted alarms with timestamps
3. Assert: set of target alarms matches expected per template
4. Assert: timing within drift budget
5. Assert: cascade lint passed at catalogue load
6. Assert: Ingest correlator promotes the expected headline

Fixtures committed under `tests/fixtures/cascade_expected/` per fault.

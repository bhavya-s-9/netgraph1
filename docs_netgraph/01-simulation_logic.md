# Simulation Logic

How the simulator works. Assumptions. Limitations.

---

## Goal

Substitute the missing real network. Behaviour realistic enough that the rest of the system cannot tell the difference between sim and reality through any northbound API.

---

## What the simulator is

A FastAPI process holding:
- 3000 device state objects in memory
- Continuous telemetry generators (syslog, SNMP, gNMI emitters)
- A scenario engine that injects faults into device state
- A CLI grader that validates NAPI's commands against vendor grammar
- BSS / CRM endpoints for customer / service / notification flows
- A fault catalogue with ~50 fault types and propagation rules
- A path engine (Dijkstra over ISIS/OSPF metrics)

Everything externally observable about a real network should be observable from the simulator. Nothing internal — like the fault label — leaks out.

---

## State model

Each device carries:

```python
@dataclass
class Device:
    hostname: str
    site: str
    region: str
    vendor: str
    role: str
    os_version: str

    # Operational state
    oper_status: Literal["UP", "DOWN", "DEGRADED"]
    admin_status: Literal["UP", "DOWN"]

    # Routing state
    bgp_neighbors: dict[str, BgpNeighborState]
    ospf_neighbors: dict[str, OspfNeighborState]
    isis_neighbors: dict[str, IsisNeighborState]

    # Interface state
    interfaces: dict[str, InterfaceState]

    # Counters (drift continuously)
    counters: dict[str, float]  # cpu_pct, mem_pct, temp_c, link_util_pct, etc.

    # Config (snapshot-able)
    running_config: dict

    # Active fault (private — never exposed)
    _active_fault: Optional[Fault]  # name-mangled in production
```

Memory footprint per device: ~7 KB. Times ~2139 named devices = ~16 MB (per [ADR-0017](adr/0017-fleet-size-rebalance.md)). Trivial.

---

## Telemetry generation

### Three streams per device

| Stream | Protocol | Rate (baseline) | Rate (fault active) |
|---|---|---|---|
| Syslog | UDP/TCP 514 (or HTTP to sim adapter) | sparse — only events | dense — alarm cascade |
| SNMP traps | UDP 162 (or HTTP) | sparse | dense |
| gNMI streaming | gRPC | periodic counter samples per 10s | counter spikes |

### Baseline drift

Every device emits low-rate counter samples continuously. Without drift, predictive agents have nothing to forecast.

Per metric, per device, every 10 seconds:

```python
new_value = previous_value + small_drift + small_noise
```

Drift parameters chosen realistically (canonical values per [01-counter_matrix.md](01-counter_matrix.md)):
- CPU: 30% baseline, **±15% daily**, ±2% noise
- Memory: 50% baseline, **±5% daily oscillation** + slow upward trend simulating workload growth
- Interface utilisation: 40% baseline, ±20% daily, traffic-pattern shaped

### Fault-driven telemetry

When a fault is injected:

1. Scenario Engine resolves the fault template
2. Template specifies which alarms fire, in what order, on which devices
3. For each alarm:
   - Render vendor-specific syslog message from template (with real device + interface identifiers substituted)
   - Render SNMP trap with correct OID and varbinds
   - Update gNMI counter values to match the fault scenario
4. Telemetry is published to the relevant streams
5. Affected devices' internal state is updated (interface DOWN, BGP session Idle, etc.)

### Cascade simulation

Faults propagate per their declared propagation rules:

```python
fault_template = {
    "fault_id": "fiber_cut",
    "primary_alarm": {"type": "interface_down", "target": "primary"},
    "cascade": [
        {"delay_ms": 100, "alarm": "transceiver_low_power", "target": "primary"},
        {"delay_ms": 500, "alarm": "bgp_lost", "target": "bgp_peers"},
        {"delay_ms": 800, "alarm": "ospf_dead", "target": "ospf_neighbors"},
    ],
}
```

The path engine determines which devices to cascade to (e.g. `bgp_peers` resolves via the routing relationships in the device's state).

---

## Fault injection

```
POST /sim/faults/inject
{
  "fault_id": "fiber_cut",
  "target_hostname": "FRA-P-01",
  "target_interface": "HundredGigE 1/1/c1"
}
```

Scenario engine:
1. Validates fault_id is in catalogue
2. Validates target device exists
3. Validates target interface exists on that device (if applicable)
4. Marks `device._active_fault = Fault(...)`
5. Triggers the cascade per template
6. Returns a "cheat channel" payload to UI — for operator-only training mode

After injection, the fault is "live" until cleared.

### Cheat channel

UI training mode subscribes to `WS /sim/cheat-channel` which broadcasts:
- "Fault X injected at time T on device Y"
- Used only for operator visualisation, never reachable by agents
- Imported and enforced by process boundary (agents have no access to this WebSocket URL)

### Clear fault

```
POST /sim/faults/clear
{ "target_hostname": "FRA-P-01" }
```

- Reverts device state to pre-fault baseline
- Emits "recovery" telemetry (interface UP, BGP Established, etc.)

---

## Fault duration and recovery

Faults can be configured as:
- **Persistent** — stays active until explicitly cleared
- **Self-recovering** — automatically clears after N seconds (modelling transient issues)
- **Cascading** — triggers another fault after N seconds (e.g. fan failure → thermal alarm after 1 hour)

---

## Path engine

Dijkstra over ISIS metrics (default) or OSPF costs.

```python
def shortest_path(src, dst, metric_field="isis_metric"):
    graph = build_networkx_graph(filter_down_links=True)
    return nx.shortest_path(graph, src, dst, weight=metric_field)
```

Used for:
- Determining which devices alarm when a link fails (the cascade)
- Validating reroute proposals
- Computing impact (which services lose their primary path)

---

## CLI grader

NAPI submits commands; sim grades them.

```
POST /sim/remediate
{
  "device": "FRA-P-01",
  "vendor": "nokia_sros",
  "protocol": "ssh_cli",
  "intent": "interface_reset",
  "commands": [
    "/configure router interface to-MUC shutdown",
    "/configure router interface to-MUC no shutdown"
  ]
}
```

### Grading pipeline

1. **Vendor known?** — if not, return 422 `vendor_unknown`
2. **Each command parses against vendor grammar?** — regex/EBNF check
3. **Commands collectively satisfy declared intent?** — lookup table per `(vendor, intent)` returns expected command set; verify all required commands present in correct order
4. **Target objects exist on the device?** — interface name, BGP neighbor, ISIS metric, etc. must reference real device elements
5. **State preconditions met?** — e.g. interface must currently be UP to be reset

If all pass: apply state change, emit recovery telemetry, return 200.
If any fail: return 422 with structured reason — NAPI can retry with correction or escalate.

### Grammar per vendor

Each vendor has a YAML grammar:

```yaml
nokia_sros:
  configure_router_interface_shutdown:
    pattern: '^/configure router interface "([^"]+)" shutdown$'
    captures: [interface_name]
  configure_router_interface_no_shutdown:
    pattern: '^/configure router interface "([^"]+)" no shutdown$'
    captures: [interface_name]
  commit:
    pattern: '^commit$'
```

### Intent verification

```yaml
intents:
  interface_reset:
    nokia_sros:
      required_commands:
        - configure_router_interface_shutdown
        - configure_router_interface_no_shutdown
        - commit
      target_match:
        - configure_router_interface_shutdown.interface_name == configure_router_interface_no_shutdown.interface_name
```

---

## BSS / CRM simulation

The sim exposes BSS endpoints with realistic data:

- ~1800 customers with anonymised but plausible names (e.g. "Bluestone Logistics")
- Each customer has SLA tier, contact methods, services, region, language
- Each service has type, primary path, backup path, bandwidth, SLA target
- Tickets and notifications recorded in-memory + persisted to Postgres

CustomerOpsAgent calls into BSS endpoints exactly as it would against a real BSS.

---

## Reproducibility

Topology generation is seed-driven. Telemetry generation has a configurable random seed too. Test runs are deterministic if seeds are pinned.

Fault injection is operator-driven (UI button or API call). Same fault into same topology at same time produces the same cascade.

---

## Performance budget

| Metric | Target |
|---|---|
| Steady-state telemetry rate | ≤ 1000 events/sec across 3000 devices |
| Peak rate during major fault | ≤ 10000 events/sec |
| Fault injection latency | < 100 ms from API call to first alarm |
| Cascade completion | < 3 seconds for typical multi-device cascade |
| CLI grading | < 50 ms per command set |
| Topology generation | < 5 seconds for full 3000-device build |

---

## Assumptions

1. Time is uniform — sim time = wall clock time, no time dilation
2. Network propagation delay between devices is negligible at sim layer (modelled in some forecasts as fixed per-hop ms)
3. Protocol timers (BGP keepalive, OSPF hello, etc.) treated abstractly — sim emits alarms when timers would have expired
4. Convergence is treated as instantaneous in most cases; for traffic engineering simulations, deterministic delay is added
5. No retransmissions modelled at packet level
6. All sim devices speak perfect telemetry — no missing or corrupt messages (modelled separately as a fault type if needed)

---

## Limitations (explicit)

1. No real protocol convergence — devices alarm when sim says they should, not because real BGP/OSPF/ISIS timers fired
2. No real packet forwarding — counter values are simulated, not derived from actual packets
3. No real CLI — vendor commands are graded but never actually parsed by a real device OS
4. No wireless RF — no signal strength, no fade margins
5. No real cryptography in 5G AKA — modelled as success/failure flag
6. No detailed hardware modelling — fan curves, power draw, electrical characteristics not simulated

These limitations are acceptable given the project goal: provide a realistic enough environment that the rest of the system architecture can be validated. Any limitation that affects realism of a specific demo is documented in the relevant ADR.

---

## Failure modes of the simulator itself

If the simulator misbehaves:

| Failure | Detection | Recovery |
|---|---|---|
| Telemetry stream stops | Ingest sees no events in 30s → alarm | Restart sim process |
| Topology corrupted | Twin loader fails on bootstrap | Regenerate from seed |
| Active fault stuck | Operator sees fault not clearing | `POST /sim/faults/clear` |
| Memory leak (~15 MB topology shouldn't leak) | RSS monitoring via Prometheus | Restart |
| CLI grader rejecting valid commands | NAPI sees 422s | Check vendor grammar YAML for the affected intent |

---

## Sim and the zero-cheat boundary

Critical: the simulator is the only component that knows the active fault identity. This must not leak.

### Mechanisms

1. `Device._active_fault` is name-mangled (`__active_fault` private)
2. No northbound API returns fault_id, fault_label, or is_faulty
3. WebSocket cheat channel is operator-only — agents don't connect to it
4. Process isolation: agents don't import `src/sim/scenario_engine.py`
5. Telemetry generation rendered from templates with placeholders substituted by real topology — never includes the literal fault name

### Verification

Tests enforce zero-cheat:

```python
def test_no_fault_id_in_topology_response():
    response = client.get("/sim/topology")
    assert "fault_id" not in response.text
    assert "is_faulty" not in response.text
    assert "active_fault" not in response.text
```

Run on every fault scenario.

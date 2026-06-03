# Safety Constraints

Declarative safety constraints evaluated before any NAPI execution. One constraint set per intent. Plain YAML. Walked top-down, fail-fast.

Defense-in-depth: same constraints re-evaluated at execution time (state may have shifted between plan approval and execution).

---

## Constraint grammar

```yaml
- intent: <intent_id>
  preconditions:
    - <expression>     # must evaluate true; otherwise BLOCKED
  blocked_by:
    - <expression>     # must evaluate false; otherwise BLOCKED
  override_allowed: <bool>      # operator may override with reason; default false
  override_safety_class: <enum> # if override permitted, max class allowed
```

Each `<expression>` references one of:

- `device.<property>` — read from Twin
- `interface.<property>` — read from Twin device subgraph
- `alternate_paths(device)` — function over Twin graph
- `alternate_paths(device, interface)` — variant excluding a specific interface
- `customer_count(device)` — services × subscribers reachable through device
- `revenue_at_risk(device)` — sum of customer.contract_monthly_eur × seconds_window
- `active_situations_on_neighbors(device)` — count of non-CLOSED Situations on graph neighbours
- `bgp_neighbor.<property>`
- `lsp.<property>`
- Logical combinators: `and`, `or`, `not`, parentheses

All expressions parsed via Pydantic + custom evaluator. No `eval`, no shell-out.

---

## The twenty constraint sets

### `interface_reset`

```yaml
- intent: interface_reset
  preconditions:
    - device.oper_status == "UP"
    - interface.admin_status == "UP"
    - alternate_paths(device, interface) >= 1
  blocked_by:
    - device.in_maintenance_window
    - device.tier == "5g_core" and customer_count(device) > 10000
  override_allowed: false
```

### `interface_shutdown`

```yaml
- intent: interface_shutdown
  preconditions:
    - alternate_paths(device, interface) >= 1
    - revenue_at_risk(device) < 50000
  blocked_by:
    - interface.role == "uplink" and alternate_paths(device, interface) == 0
    - active_situations_on_neighbors(device) > 3
  override_allowed: true
  override_safety_class: medium_risk
```

### `interface_unshutdown`

```yaml
- intent: interface_unshutdown
  preconditions:
    - interface.admin_status == "DOWN"
  blocked_by:
    - device.in_maintenance_window
  override_allowed: false
```

### `clear_bgp_neighbor`

```yaml
- intent: clear_bgp_neighbor
  preconditions:
    - bgp_neighbor.state in ["Established", "Active", "Idle"]
  blocked_by:
    - device.in_maintenance_window
    - bgp_neighbor.prefix_count > 100000 and alternate_paths(device) == 0
  override_allowed: true
  override_safety_class: medium_risk
```

### `apply_bgp_dampening`

```yaml
- intent: apply_bgp_dampening
  preconditions:
    - bgp_neighbor.state == "Established"
    - half_life_sec >= 60
    - max_suppress_sec <= 3600
  blocked_by: []
  override_allowed: false
```

### `unsuppress_bgp_prefix`

```yaml
- intent: unsuppress_bgp_prefix
  preconditions:
    - prefix.dampened == true
  blocked_by:
    - prefix.origin_as_unknown == true
  override_allowed: true
  override_safety_class: low_risk
```

### `apply_prefix_filter`

```yaml
- intent: apply_prefix_filter
  preconditions:
    - bgp_neighbor.state == "Established"
    - len(prefix_list) > 0
  blocked_by:
    - direction == "out" and customer_count(device) > 50000
  override_allowed: true
  override_safety_class: high_risk
```

### `apply_rpki_filter`

```yaml
- intent: apply_rpki_filter
  preconditions:
    - bgp_neighbor.state == "Established"
    - device.rpki_cache_reachable == true
  blocked_by:
    - device.role == "RR"
  override_allowed: false
```

### `traffic_failover`

```yaml
- intent: traffic_failover
  preconditions:
    - alternate_paths(device, interface) >= 1
    - new_metric > interface.current_metric
    - alternate_path.spare_capacity_gbps >= interface.utilization_gbps
    - not creates_loop(device, interface, new_metric)
  blocked_by:
    - device.in_maintenance_window
    - device.tier == "5g_core" and customer_count(device) > 10000
  override_allowed: true
  override_safety_class: high_risk
```

### `clear_ospf_process`

```yaml
- intent: clear_ospf_process
  preconditions:
    - device.ospf_neighbor_count > 0
  blocked_by:
    - device.in_maintenance_window
    - active_situations_on_neighbors(device) > 1
    - device.role in ["P", "RR"]
  override_allowed: true
  override_safety_class: high_risk
```

### `clear_isis_neighbor`

```yaml
- intent: clear_isis_neighbor
  preconditions:
    - isis_neighbor.state == "Up"
  blocked_by:
    - device.in_maintenance_window
    - active_situations_on_neighbors(device) > 2
  override_allowed: true
  override_safety_class: medium_risk
```

### `correct_isis_metric`

```yaml
- intent: correct_isis_metric
  preconditions:
    - interface.isis_enabled == true
    - metric > 0 and metric < 16777215
    - not creates_loop(device, interface, metric)
  blocked_by:
    - active_situations_on_neighbors(device) > 1
  override_allowed: true
  override_safety_class: high_risk
```

### `re_signal_lsp`

```yaml
- intent: re_signal_lsp
  preconditions:
    - lsp.head_end == device
    - lsp.state in ["Up", "Down"]
  blocked_by:
    - lsp.backup_state != "Up"
  override_allowed: true
  override_safety_class: medium_risk
```

### `swap_to_backup_tunnel`

```yaml
- intent: swap_to_backup_tunnel
  preconditions:
    - lsp.backup_configured == true
    - lsp.backup_state == "Up"
  blocked_by: []
  override_allowed: false
```

### `clear_ldp_session`

```yaml
- intent: clear_ldp_session
  preconditions:
    - ldp_peer.state == "Operational"
  blocked_by:
    - device.in_maintenance_window
    - device.role == "P" and active_situations_on_neighbors(device) > 0
  override_allowed: true
  override_safety_class: medium_risk
```

### `rollback_to_golden`

```yaml
- intent: rollback_to_golden
  preconditions:
    - snapshot.exists == true
    - snapshot.vendor == device.vendor
    - snapshot.captured_at <= now()
  blocked_by:
    - device.in_maintenance_window == false and customer_count(device) > 5000
  override_allowed: true
  override_safety_class: high_risk
```

### `apply_qos_policy`

```yaml
- intent: apply_qos_policy
  preconditions:
    - policy_name in device.supported_policies or policy_pushable(device, policy_name)
  blocked_by: []
  override_allowed: false
```

### `disable_offending_port`

```yaml
- intent: disable_offending_port
  preconditions:
    - interface.admin_status == "UP"
    - alternate_paths(device, interface) >= 1
    - interface.role != "critical_uplink"
  blocked_by:
    - revenue_at_risk(device) > 100000
  override_allowed: true
  override_safety_class: medium_risk
```

### `enable_storm_control`

```yaml
- intent: enable_storm_control
  preconditions:
    - device.supports_storm_control == true
    - broadcast_pct > 0 and broadcast_pct < 100
  blocked_by: []
  override_allowed: false
```

### `enable_amf_overload_control`

```yaml
- intent: enable_amf_overload_control
  preconditions:
    - device.role == "AMF"
    - device.cpu_pct > 80
    - target_load_reduction_pct >= 10 and target_load_reduction_pct <= 90
  blocked_by:
    - device.amf_instance_count == 1   # last surviving AMF instance
  override_allowed: false
```

---

## Universal blocked-by additions

These apply to every intent regardless of catalogue entry:

```yaml
universal_blocked_by:
  - device.exists == false
  - device.unreachable_management == true
  - confidence == "LOW"                   # LOW confidence never executes
  - operator.role == "auditor"            # auditor cannot approve
```

Loaded by the safety engine and merged into every constraint set at evaluation time.

---

## Evaluator behaviour

```python
def evaluate(intent_id: str, params: dict, twin: TwinClient) -> SafetyResult:
    constraint = constraints[intent_id]
    context = build_context(params, twin)

    for pre in constraint.preconditions:
        if not evaluate_expression(pre, context):
            return SafetyResult.BLOCKED(reason=f"precondition failed: {pre}")

    for block in constraint.blocked_by + universal_blocked_by:
        if evaluate_expression(block, context):
            return SafetyResult.BLOCKED(reason=f"blocked by: {block}")

    return SafetyResult.OK
```

Result types: `OK`, `BLOCKED(reason)`, `OVERRIDE_REQUIRED(reason)`.

---

## Override flow

When `override_allowed: true`:

1. Safety gate returns `OVERRIDE_REQUIRED` with reason
2. UI shows override prompt with safety class
3. Operator types reason (≥ 20 chars) and clicks override
4. Audit records `SAFETY_OVERRIDE` event with: operator, intent, reason, blocked-by clause
5. Counted toward `situation.safety_override_count`
6. Promotion to wiki blocked if `safety_override_count > 0`

---

## File layout

```
src/napi/safety/
├── constraints.yaml        # All 20 intent constraint sets
├── universal.yaml          # Universal blocked-by
├── functions.py            # creates_loop, alternate_paths, etc.
├── evaluator.py            # The walker
└── shacl_engine.py         # Optional pyshacl backing (deferred)
```

---

## Test coverage

For each intent:

1. Construct a passing scenario → `OK`
2. For each precondition: construct a violating scenario → `BLOCKED(precondition)`
3. For each blocked_by: construct a triggering scenario → `BLOCKED(blocked_by)`
4. Universal blocks: device not in twin, confidence LOW → `BLOCKED`
5. Override path: blocked → operator override → executes → audit records override

Coverage target: every clause exercised both positively and negatively. Enforced via parametrised pytest.

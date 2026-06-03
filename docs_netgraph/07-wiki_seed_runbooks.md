# Wiki Seed Runbooks

Bodies of the seed runbooks shipped with the wiki at first build. Operators extend over time. Each runbook is a markdown file with YAML frontmatter.

Stored at runtime as `wiki/default/runbooks/<slug>.md`.

The 10 high-value runbooks below cover the most common operational situations. All bodies authored from public-knowledge sources (RFCs, vendor public documentation patterns, telco operational norms). No vendor-confidential content.

---

## 1. `runbooks/fiber_cut_response.md`

```markdown
---
title: Fibre Cut Response Runbook
slug: fiber-cut-response
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [traffic_failover, manual_escalation]
fault_categories: [Physical]
authoritative: high
references: ["RFC 2863", "ITU-T G.694.1"]
---

# Fibre Cut Response

## Symptoms

- `interface_down` on the affected interface
- `transceiver_low_power` (Rx power drops sharply, often -30 dBm or below)
- Cascade within 1.5 seconds: BGP `Idle`, OSPF `Down`, ISIS `Down` for neighbours over the link
- MPLS LSPs traversing the link transition to `Down`; backup tunnels take over if configured

## Diagnosis sequence

1. Verify interface state from device: confirm `oper_status == DOWN` and `admin_status == UP` (admin-down means operator action, not a cut)
2. Check optical Rx power: a true cut produces `< -30 dBm` Rx; transceiver fault may show similar reading but absent the cascade pattern
3. Check the neighbour device's perspective via Twin: if the neighbour also shows `interface_down` on the matching port → physical layer fault confirmed
4. Identify affected services via `twin.get_impact(device)` and the affected interface

## Recommended action

- **Primary**: `traffic_failover` — bump ISIS metric on the affected interface to push traffic onto the alternate backbone path
- **Required precondition**: alternate path has spare capacity ≥ rerouted traffic, with no resulting loops
- **Secondary**: open field-dispatch ticket for physical repair

## Reversal

After fibre is spliced and link returns: restore ISIS metric to its original value (from `napi_snapshots`). Twin reconverges as link comes up.

## Special cases

- If the link is on a Tier-1 backbone P↔P with no spare alternate capacity: escalate, do not reroute (would congest the alternate)
- If 5G core sites depend on the link: notify Customer Ops Agent for proactive subscriber notification
- Recurrent cuts on the same span (≥ 3 in 30 days): operational review of the fibre route — consider re-routing the service path away from the troubled span

## Audit trail

Every `traffic_failover` execution captures: pre-failover ISIS metric, post-failover metric, alternate path used, customer impact, twin reconvergence time.
```

---

## 2. `runbooks/bgp_session_troubleshooting.md`

```markdown
---
title: BGP Session Troubleshooting Runbook
slug: bgp-session-troubleshooting
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [clear_bgp_neighbor, apply_bgp_dampening, unsuppress_bgp_prefix]
fault_categories: [L3 Routing]
authoritative: high
references: ["RFC 4271", "RFC 2439"]
---

# BGP Session Troubleshooting

## Symptoms

- `bgp_session_drop` (state Established → Idle)
- `bgp_flap` (rapid Idle/Established cycling)
- `bgp_route_dampening` (prefixes from a peer suppressed)
- Routing table churn downstream

## Diagnosis sequence

1. Identify the peer IP and the local device
2. Pull recent BGP state changes for that peer (last 15 minutes)
3. Distinguish:
   - **Hold-timer expiry** — peer unreachable; check L1/L2 first
   - **Notification received** — peer terminated cleanly; check peer-side logs
   - **Open failure** — config mismatch (AS number, family, capability)
   - **Damping** — flap penalty exceeded local threshold
4. Check peer's AS number and local AS match what's configured
5. If multiple sessions on the same device are flapping simultaneously: investigate device CPU/memory or upstream issue, not BGP-specific

## Recommended action

- **Stuck-Idle session with intact L1/L2**: `clear_bgp_neighbor` (soft reset preferred)
- **Repeated flaps**: `apply_bgp_dampening` with reasonable parameters (half-life 900s, suppress 2000, reuse 750, max-suppress 3600)
- **Dampened prefix that's now stable**: `unsuppress_bgp_prefix`

## Preconditions

- Peer device is reachable
- Local device is healthy (CPU < 85%, no memory exhaustion)
- Not in maintenance window
- No active situations on neighbour devices

## Reversal

- `clear_bgp_neighbor` is self-reverting (the session re-establishes)
- `apply_bgp_dampening` reversed by `remove_bgp_dampening`

## Special cases

- iBGP route-reflector clients require special attention — clearing a session can cause client-wide reconvergence
- For full-table peers (≥ 100k prefixes): use `soft` reset always; hard reset triggers heavy reconvergence
- BGP hijack suspected: see `runbooks/bgp_hijack_response.md`
```

---

## 3. `runbooks/ospf_adjacency_recovery.md`

```markdown
---
title: OSPF Adjacency Recovery Runbook
slug: ospf-adjacency-recovery
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [clear_ospf_process]
fault_categories: [L3 Routing]
authoritative: high
references: ["RFC 2328"]
---

# OSPF Adjacency Recovery

## Symptoms

- `ospf_adjacency_loss` (state Full → Down)
- Adjacency dead-timer expiry messages
- LSA flood storm in worst case (`ospf_lsa_storm`)

## Diagnosis sequence

1. Identify the OSPF process ID and the neighbour
2. Verify interface and L1 health — adjacency loss is usually downstream of physical/link issue
3. Check OSPF hello reception — silent failure may indicate one-way connectivity (filter or MTU issue)
4. Check Area config consistency: mismatched authentication, area type, network type all break adjacency formation
5. If LSA storm: check for redistribution loops, route map oscillation, or a misbehaving neighbour

## Recommended action

- **Adjacency Down with L1 healthy and config consistent**: `clear_ospf_process <pid>`
- **LSA storm**: do NOT clear; investigate the source first (likely a redistribution issue or a buggy neighbour)
- **Persistent failure post-clear**: `manual_escalation` for routing-team review

## Preconditions

- Device not in maintenance window
- Other OSPF neighbours stable (don't cascade-disrupt)
- Device CPU < 80%

## Reversal

`clear_ospf_process` is self-reverting (adjacency re-forms; full SPF runs).

## Special cases

- Designated Router (DR) for the segment: clearing the DR triggers DR election + full LSDB resync; brief network instability expected
- Stub area / NSSA: limited route propagation; check stub config matches across all area routers
```

---

## 4. `runbooks/isis_metric_change_procedure.md`

```markdown
---
title: ISIS Metric Change Procedure
slug: isis-metric-change-procedure
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [correct_isis_metric, traffic_failover]
fault_categories: [L3 Routing]
authoritative: high
references: ["ISO 10589", "RFC 1142"]
---

# ISIS Metric Change Procedure

## When to change ISIS metrics

- **Traffic engineering** — shift traffic off a congested or scheduled-maintenance link
- **Recover from misconfiguration** — restore the canonical metric for a link that was set wrong
- **Fast failover** — pre-empt a fibre cut by bumping metric high before the cut occurs (rare)

## Procedure

1. Determine the current metric on the interface
2. Verify alternate path: `twin.get_alternates(device, interface)` must return ≥ 1
3. Verify alternate path capacity: `alternate_path.spare_capacity_gbps >= rerouted_traffic_gbps`
4. Verify no loops: deterministic path engine reports no resulting cycle
5. Apply the new metric — wide metric (`metric 16777214`) effectively removes the link from path computation
6. Confirm SPF runs and traffic shifts (counter check on alternate, drop on original)

## Reversal

`correct_isis_metric` reverse intent restores the prior metric. Snapshot captured before forward action.

## Common pitfalls

- Forgetting `level-1` vs `level-2` distinction — wrong level affects the wrong topology slice
- Forgetting OSPF cost = ISIS metric in this build — changing one without the other causes inconsistent shortest paths in dual-IGP scenarios
- Setting metric to max on the last remaining path to a device — black-holes traffic; safety gate catches this

## Special cases

- Link with active 5G N3 / URLLC slice traffic: low-latency requirement may not survive reroute; reroute requires URLLC-safe alternate path
```

---

## 5. `runbooks/lsp_re_signalling.md`

```markdown
---
title: MPLS LSP Re-Signalling
slug: lsp-re-signalling
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos]
applicable_intents: [re_signal_lsp, swap_to_backup_tunnel]
fault_categories: [MPLS]
authoritative: high
references: ["RFC 3209", "RFC 4090"]
---

# MPLS LSP Re-Signalling

## Symptoms

- `lsp_down` — single LSP failure
- `rsvp_session_fail` — signalling-layer failure
- `te_tunnel_reoptimization` — routine path recompute event

## Diagnosis sequence

1. Identify the LSP by name (e.g. `te-tunnel-PAR-FRA-01`)
2. Check head-end device: who initiates the LSP?
3. Check explicit-route object (ERO) — does it traverse a failed link?
4. Check backup configuration — is FRR (Fast Reroute) configured? Did backup activate?

## Recommended action

- **LSP Down with backup configured and Up**: `swap_to_backup_tunnel`
- **LSP Down with no backup or backup also Down**: `re_signal_lsp` — force re-signal with new path
- **Reoptimisation event (low severity)**: typically informational; only act if causing congestion

## Preconditions

- Head-end device is healthy
- For `swap_to_backup_tunnel`: backup tunnel state must be Up
- For `re_signal_lsp`: alternate path must be physically available

## Reversal

- `swap_to_backup_tunnel` reverses to primary via `restore_primary_tunnel` (when primary recovers)
- `re_signal_lsp` is one-shot; no reversal beyond next reoptimisation

## Special cases

- LSP carrying URLLC slice traffic: latency-sensitive — confirm new path satisfies slice SLA
- Multiple LSPs sharing a link: bulk failure expected if the link is gone — proceed in priority order
```

---

## 6. `runbooks/amf_overload_response.md`

```markdown
---
title: AMF Overload Response Runbook
slug: 5g-amf-overload-response
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [ericsson]
applicable_intents: [enable_amf_overload_control]
fault_categories: [5G Core]
authoritative: high
references: ["3GPP TS 23.501 §5.19", "3GPP TS 29.518"]
---

# AMF Overload Response

## Symptoms

- `amf_overload` alarm raised
- N1 NAS registration rejection rate rises sharply (e.g. > 20%)
- AMF CPU sustained ≥ 80%
- N1 registration request queue depth growing

## Diagnosis sequence

1. Identify the AMF instance
2. Confirm via Twin: AMF status, CPU, registration rate, rejection rate
3. Verify event isn't downstream: check NRF availability (AMF can hang waiting on NRF lookups)
4. Check if multiple AMF instances in the same set are overloaded — indicates fleet-wide event (mass event, regional outage, etc.) not single-instance fault

## Recommended action

- **Single AMF overload**: `enable_amf_overload_control` with `target_reduction_pct=20` initially; escalate to 40% if not resolved within 5 minutes
- **Fleet-wide overload**: do NOT throttle aggressively; investigate root cause (NRF down? mass UE event?); consider temporarily expanding AMF instance count

## Preconditions

- AMF role match
- CPU > 80% (overload control with low load = unnecessary subscriber impact)
- Not the last surviving AMF instance in the set

## Reversal

`clear_amf_overload_control` releases throttling.

## Special cases

- During known mass events (sporting events, festivals): overload control may be activated pre-emptively per operational policy
- URLLC subscribers must be protected — overload control with URLLC carve-out is preferred where supported
```

---

## 7. `runbooks/config_drift_remediation.md`

```markdown
---
title: Config Drift Remediation
slug: config-drift-remediation
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [rollback_to_golden]
fault_categories: [Configuration]
authoritative: high
---

# Config Drift Remediation

## Symptoms

- `config_drift` — running config differs from last-known-good snapshot
- `unauthorized_config_change` — change committed by unexpected user/source

## Diagnosis sequence

1. Identify drift items via Config Management Agent diff
2. Classify each drift item: SAFE / CONCERNING / DANGEROUS
   - **SAFE**: cosmetic, comments, timestamps
   - **CONCERNING**: out-of-policy but not breaking
   - **DANGEROUS**: security or routing-policy violation
3. Determine why drift exists: emergency operator action, scheduled change, or unauthorised access

## Recommended action

- **DANGEROUS drift with no associated change ticket**: `rollback_to_golden` — but first **notify operator** for confirmation given the security implications
- **CONCERNING drift, recent change ticket exists**: accept as new golden (update baseline)
- **SAFE drift**: log only; no action

## Preconditions

- Snapshot exists for the device
- Snapshot is recent (≤ 720 hours by default)
- Snapshot wasn't itself captured during an unauthorised change window

## Reversal

`rollback_to_golden` is itself the recovery action; no reverse (rollback is irreversible in practice — if you regret, restore from a different snapshot).

## Special cases

- ACL changes during active incident response: may be operator-intentional emergency action; do not auto-rollback security-blocking ACLs without explicit operator clearance
- Pending config change in confirmation window: respect the safety net; let `commit confirmed` auto-revert if applicable
```

---

## 8. `runbooks/customer_notification_templates.md`

```markdown
---
title: Customer Notification Templates
slug: customer-notification-templates
version: 1.0
last_reviewed: 2026-05-27
applicable_intents: [customer_notify]
fault_categories: [Service]
authoritative: high
---

# Customer Notification Templates

## Templates per channel × language × severity

### Service impact — Email — English

```
Subject: Service impact notification — <CUSTOMER_NAME>

Dear <CUSTOMER_NAME> Operations team,

We're notifying you of a service impact affecting your <SERVICE_NAME> service.

Status: <STATUS>
Detected at: <DETECTED_AT_LOCAL>
Estimated time to resolution: <ETA>
Affected sites: <AFFECTED_SITES>

Our network operations team is actively working on resolution. No action is required from your side.

For status updates, contact your account manager or reply to this email.

Reference: <TICKET_ID>
```

### Service impact — SMS — English

```
[<OPERATOR>]: Service <SERVICE_ID> degraded since <START>. ETA <ETA>. Ref <TICKET_ID>. No action needed.
```

### SLA breach credit — Email — English

```
Subject: SLA credit applied — <SERVICE_NAME>

Dear <CUSTOMER_NAME>,

A service-level credit of EUR <CREDIT_AMOUNT> has been applied to your <SERVICE_NAME> account for the service degradation observed on <DATE>.

Breach window: <START> to <END>
Total downtime: <DOWNTIME_MIN> minutes
Credit calculation: <CALCULATION>

This credit will appear on your next invoice. For questions, please contact your account manager.

Reference: <CREDIT_ID>
```

## Localisation policy

- Auto-detect customer's preferred language from `customer.language`
- Fallback to English if translation unavailable
- Respect customer's `contact_methods` whitelist — don't send SMS to customers who opted out

## Suppression rules

- Don't send same notification more than once per Situation
- Suppress notifications during operator-declared maintenance window when customer was pre-notified
- Suppress between 22:00 and 06:00 site-local time for non-critical (`severity < high`) events

## Customer Ops Agent generates payload, BSS sink delivers

The Customer Ops Agent assembles the notification payload (template + variables + channel + language). The simulated BSS sink (`/sim/bss/notify`) records every notification with delivery status.
```

---

## 9. `runbooks/ddos_mitigation.md`

```markdown
---
title: DDoS Mitigation Runbook
slug: ddos-mitigation
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [blackhole_route, apply_qos_policy]
fault_categories: [Security]
authoritative: high
references: ["RFC 4732", "RFC 5635"]
---

# DDoS Mitigation

## Symptoms

- `ddos_attack` — anomalous traffic rate
- Source IP diversity high (no single source)
- SYN flood signature or volumetric pattern
- Interface congestion downstream

## Diagnosis sequence

1. Identify victim prefix (target IP range)
2. Identify ingress points — which interfaces are receiving the storm?
3. Classify attack type: volumetric, protocol abuse, application-layer
4. Check upstream provider relationships — if attack is large, contact upstream for filtering at their edge

## Recommended action

- **Volumetric attack with known victim prefix**: `blackhole_route` — discard traffic to the victim at the network edge
- **Limited-scale attack**: `apply_qos_policy` rate-limiting on the ingress interface
- **Multi-vector / sustained attack**: escalate to security team for off-net scrubbing service

## Preconditions

- Victim prefix must not be a critical internal prefix
- Victim prefix must not be a protected-customer prefix (operator-marked do-not-blackhole)
- Not the default route

## Reversal

`blackhole_route` reversed by removing the route; coordinate with the victim customer first — they may want to confirm the attack has subsided.

## Special cases

- Customer expecting high traffic (legitimate event): pre-coordinated; don't auto-classify as attack
- Attack from a small set of sources: `acl_block_source` preferred over blackhole — discriminates legitimate traffic
- Sustained > 4 hours: legal / law-enforcement notification per policy

## Audit

Every DDoS mitigation captures: detected pattern, victim prefix, sources sampled, action taken, traffic delta pre/post.
```

---

## 10. `runbooks/maintenance_window_creation.md`

```markdown
---
title: Maintenance Window Creation
slug: maintenance-window-creation
version: 1.0
last_reviewed: 2026-05-27
applicable_intents: []
authoritative: high
---

# Maintenance Window Creation

## Purpose

A maintenance window declares a time range during which specified devices may be subject to operator-driven disruption (firmware upgrade, config push, hardware replacement). Inside a window, safety constraints relax for the listed devices: agents won't auto-reroute or restart processes on these devices without operator override.

## Window definition

Each window has:
- Name
- Device glob (e.g. `PE-FRA-*`, `BBP-LON-0[1-3]`)
- Start time (UTC) — operator picks site-local time, UI converts
- End time
- Reason (free text, ≥ 20 chars)
- Created-by operator

## Process

1. Click "Schedule maintenance" on Operations tab
2. Fill modal: name, glob, start/end (site-local), reason
3. UI converts site-local time to UTC, validates non-overlap with prior windows
4. POST `/maintenance/windows`
5. Audit `MAINTENANCE_WINDOW_SCHEDULED`

## Effect during the window

- Safety constraint `device.in_maintenance_window` returns true for matching devices
- Most intents become safety-blocked unless explicit override
- Customer Ops Agent suppresses non-critical notifications for impacted customers (only critical events fire)
- Operations tab badges matching devices with `[MW]`
- Map tab shows clock icon

## Cancellation / extension

- `DELETE /maintenance/windows/<id>` to cancel
- `PATCH /maintenance/windows/<id>` to extend (operator can shift end-time later only — never earlier without explicit confirmation)
- Audit each modification

## Best practices

- Schedule windows during low-traffic periods per site timezone
- Notify affected customers 24h in advance (Customer Ops Agent template available)
- Test the change at one device first if rolling out fleet-wide
- Keep windows tight — broad windows reduce alarm signal quality
```

---

## Wiki seeding script

Initial seeding:

```bash
python scripts/seed_wiki.py
```

Copies these 10 runbooks plus the meta files (`index.md`, `log.md`, `meta/schema.md`, `meta/lint-rules.md`, `meta/failures-log.md`) into `wiki/default/`. Initialises the wiki git repo with a "wiki: seed v1" commit.

After seeding, operator may add more runbooks via:

```bash
edit wiki/default/runbooks/new_runbook.md
git -C wiki/default add . && git -C wiki/default commit -m "operator: add new runbook"
```

Embeddings refresh automatically via the wiki maintainer's embedding step.

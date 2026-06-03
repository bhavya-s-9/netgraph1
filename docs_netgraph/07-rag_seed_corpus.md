# RAG Seed Corpus

Bodies of the seed reference documents ingested into pgvector at first build. ~32 documents covering RFCs, vendor command references, SOPs, and CVE advisories.

Authored from public-knowledge sources (IETF RFCs are openly redistributable; vendor docs paraphrased not copied; CVE advisories quoted from NVD/public databases).

Stored under `data/rag_sources/`.

---

## File layout

```
data/rag_sources/
├── LICENSE.md
├── runbooks/        (10 files — see 07-wiki_seed_runbooks.md)
├── rfc_summaries/   (8 files — below)
├── vendor_docs/     (6 files — below)
├── sops/            (4 files — below)
└── cve_advisories/  (4 files — below)
```

Runbooks shown in `07-wiki_seed_runbooks.md` are also ingested into RAG (same content, different retrieval surface).

---

## RFC summaries (8)

Each RFC summary is a paraphrased operator-friendly version. Full RFC at the IETF URL referenced.

### `rfc_summaries/rfc4271_bgp.md`

```markdown
---
title: BGP-4 (RFC 4271) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [L3 Routing]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc4271
---

# BGP-4 — operator summary

BGP is the inter-AS routing protocol of the Internet. Operates over TCP port 179.

## Session states (FSM)

Idle → Connect → Active → OpenSent → OpenConfirm → Established → (Idle on disconnect)

- **Idle**: no session attempted
- **Connect**: TCP setup in progress
- **Active**: TCP failed; listening for incoming
- **OpenSent**: Open message sent, awaiting peer
- **OpenConfirm**: Open accepted, awaiting Keepalive
- **Established**: bi-directional session up

Hold-timer: typically 90s, negotiated. If no Keepalive in hold-timer, session torn down ("hold timer expired").

## Routes and attributes

- NLRI (network-layer reachability information) advertised per AF (IPv4 unicast, IPv6 unicast, VPNv4, ...)
- Path attributes: AS_PATH, NEXT_HOP, LOCAL_PREF, MED, COMMUNITY, ...
- Best-path selection: LOCAL_PREF > AS_PATH length > MED > ... (vendor-extended)

## Common operator issues

- **Hold-timer expiry** → session drop. Causes: L1/L2 fault, peer crash, control-plane starvation
- **AS mismatch** → Open failure. Configuration error
- **MD5 mismatch** → TCP authentication failure (RFC 2385)
- **Path-attribute parsing error** → Notification sent; session reset (CVE class)
- **Route flap** → BGP dampening (RFC 2439) suppresses propagation

## Health indicators

- Session up time (long uptime = stable)
- Prefix counts in/out (compare to expected)
- Message rate (sustained high rate suggests churn)
- Last error code

## Operator actions

- `clear_bgp_neighbor` — force session reset (`soft` preferred for full-table peers)
- `apply_bgp_dampening` — suppress flap propagation
- `apply_prefix_filter` — control which prefixes are accepted/announced
- `apply_rpki_filter` — validate prefix origins against RPKI database
```

### `rfc_summaries/rfc2328_ospf.md`

```markdown
---
title: OSPFv2 (RFC 2328) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [L3 Routing]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc2328
---

# OSPFv2 — operator summary

Link-state IGP. Areas, LSAs, SPF (Dijkstra). Multicast 224.0.0.5 / 224.0.0.6 on broadcast media.

## Neighbour states

Down → Init → 2-Way → ExStart → Exchange → Loading → Full

Full = adjacency formed; LSDBs synchronised.

## Hello protocol

Hellos every `HelloInterval` (10s default). DeadInterval typically 4×Hello (40s). Mismatched intervals or area config → no adjacency.

## LSAs

- Type 1: Router LSA (intra-area)
- Type 2: Network LSA (broadcast media)
- Type 3: Summary LSA (inter-area)
- Type 4: ASBR Summary
- Type 5: External LSA (external routes)
- Type 7: NSSA External

## Common operator issues

- **Adjacency stuck in ExStart** → DR/BDR election issue
- **One-way adjacency** → MTU mismatch or filter dropping hellos one direction
- **LSA flood storm** → redistribution loop, oscillating route, or peer bug
- **Dead-timer expiry** → peer down or hello suppression

## Operator actions

- `clear_ospf_process <pid>` — restart OSPF; re-flood LSDB
- `ospf_change_cost <interface> <new>` — traffic engineer per interface
- Investigate area config consistency: authentication, area type
```

### `rfc_summaries/rfc1142_isis.md`

Similar paraphrased summary for ISIS (ISO 10589 / RFC 1142). Covers L1/L2 hierarchy, system IDs, ISIS metrics, adjacency states (UP, INIT, DOWN), TLVs, common operator issues (metric mismatch, authentication, MTU), and operator actions (`clear_isis_neighbor`, `correct_isis_metric`).

### `rfc_summaries/rfc3209_rsvp_te.md`

Paraphrased summary for RSVP-TE LSP signalling. Covers Path/Resv messages, ERO (Explicit Route Object), bandwidth reservation, FRR (Fast Reroute per RFC 4090), common issues (path errors, reservation failures, no-route), actions (`re_signal_lsp`, `swap_to_backup_tunnel`).

### `rfc_summaries/rfc5036_ldp.md`

LDP summary. Sessions (TCP 646), Hello discovery, label binding, common issues (session drops, label exhaustion), operator action `clear_ldp_session`.

### `rfc_summaries/rfc4090_mpls_frr.md`

MPLS Fast Reroute — link protection, node protection. Backup tunnels. Trigger conditions. Convergence within 50ms target.

### `rfc_summaries/rfc7908_route_leaks.md`

BGP route leaks. Six categories. Detection signatures. Mitigation: prefix-list, AS-path filtering, RPKI ROV.

### `rfc_summaries/rfc4987_syn_flood.md`

SYN flood mitigation. SYN cookies, connection rate-limiting, upstream filtering, scrubbing services.

---

## Vendor doc summaries (6)

Paraphrased vendor-specific operator notes. NOT copied from vendor proprietary docs.

### `vendor_docs/cisco_iosxr_bgp_clear.md`

```markdown
---
title: Cisco IOS-XR BGP Clear Operations
source_type: vendor_doc
applicable_vendors: [cisco_iosxr]
applicable_intents: [clear_bgp_neighbor]
authoritative: medium
---

# Cisco IOS-XR — BGP Clear

## Command

```
clear bgp <af> <neighbor> [soft]
```

`af`: `ipv4 unicast`, `ipv6 unicast`, `vpnv4 unicast`, `l2vpn evpn`, etc.

## Soft vs hard reset

- `soft` reset uses RFC 2918 Route Refresh — no TCP session torn down; routes re-advertised
- Without `soft` (hard reset) — TCP session terminated and re-established; significantly more disruptive

## When to soft-clear

- Inbound policy changed and want to re-apply
- Outbound policy changed and want to re-announce
- Suspected stale state

## When to hard-clear

- Session stuck (Idle, Active) and soft is meaningless
- Suspected control-plane corruption

## Side effects

- Soft: routes briefly invalid; reconverges in seconds for typical peer
- Hard: full TCP teardown; full-table reconverge can take 5-30 seconds with major peers

## Recommended

Always soft first. Hard only if soft doesn't restore healthy state.
```

### `vendor_docs/cisco_iosxe_interface_recovery.md`

Paraphrased operator note on recovering an err-disabled or admin-down interface on IOS-XE. Covers `shutdown` / `no shutdown` sequence, err-disable causes (bpdu-guard, storm-control, EtherChannel-misconfig), and `errdisable recovery cause <reason>` config option.

### `vendor_docs/nokia_sros_md_cli_basics.md`

Paraphrased operator note on Nokia SR-OS MD-CLI: `edit-config exclusive` mode, candidate config vs running, `commit` semantics, rollback (`/admin rollback`), differences from classic CLI.

### `vendor_docs/juniper_junos_commit_confirmed.md`

Junos `commit confirmed <minutes>` — auto-rollback safety net. Use cases: remote config changes where you might lose access. After successful test, `commit` again to make permanent. Otherwise auto-reverts.

### `vendor_docs/huawei_vrp_displays.md`

Common Huawei VRP display commands: `display interface`, `display bgp peer`, `display isis peer`, `display device`, `display memory-usage`. Show-vs-edit semantics in VRP.

### `vendor_docs/ericsson_5g_amf_config.md`

Ericsson 5G AMF overload control configuration semantics. `target-reduction` parameter (0-100%), duration, automatic decay. References 3GPP TS 23.501.

---

## SOPs (Standard Operating Procedures) (4)

### `sops/rollback_procedure.md`

```markdown
---
title: Rollback Procedure
source_type: sop
authoritative: high
---

# Rollback Procedure

A rollback is the recovery action when a NAPI execution fails or produces unexpected results.

## When to roll back

- Confirmation poll timed out (`TWIN_RECONVERGED` did not fire within SLA)
- Operator observes immediate adverse effect (customer reports outage)
- Safety check fails at execution time (post-approval re-check)

## Steps

1. NAPI captures the rollback intent from the original plan's `reversal_intent` field
2. Reversal-specific commands generated using the pre-execution snapshot
3. Defense-in-depth safety check runs (rollback is itself an action; preconditions must hold)
4. Operator approval required for rollback (separate plan_id)
5. NAPI executes the reversal
6. Confirmation poll runs again — twin must reconverge to pre-execution state

## Non-rollbackable intents

Some intents are inherently non-reversible:
- `clear_bgp_neighbor` (the session re-established; no "un-clear")
- `clear_ospf_process` (same)
- `enable_amf_overload_control` (irreversible after activation; release via `clear_amf_overload_control`)

For these, rollback means: do nothing, escalate, investigate the original failure.

## Audit

Rollback events recorded as `ROLLBACK` in audit chain with:
- Original plan_id
- Reversal plan_id
- Reason (confirmation_timeout / safety_recheck_failed / operator_initiated)
- Rollback outcome (success / failed)
```

### `sops/incident_escalation.md`

Escalation policy. P1/P2/P3/P4 severity, route to teams, on-call schedule integration (deferred in v1), SLA targets per priority.

### `sops/change_approval.md`

Change-approval process. Pre-approved (e.g. `interface_reset`), standard (e.g. `traffic_failover`), emergency (e.g. `blackhole_route` during attack). Documentation requirements per category.

### `sops/maintenance_window_creation.md`

Mirrors content in `07-wiki_seed_runbooks.md` runbook 10. Both surfaces (wiki + RAG) for retrieval.

---

## CVE advisories (4)

Quoted from NVD (public domain).

### `cve_advisories/cve_2017_3881.md`

```markdown
---
title: CVE-2017-3881 — Cisco IOS / IOS XE Smart Install RCE
source_type: cve
authoritative: critical
url: https://nvd.nist.gov/vuln/detail/CVE-2017-3881
fault_categories: [Security]
---

# CVE-2017-3881

## Summary

A vulnerability in the Smart Install Client feature of Cisco IOS and IOS XE could allow an unauthenticated remote attacker to cause a reload of an affected device or execute arbitrary code on it. The vulnerability is due to improper validation of packet data.

## Affected

- Cisco IOS / IOS XE devices with Smart Install Client enabled
- TCP port 4786 reachable

## Severity

CVSS v3.0: 9.8 (Critical)

## Mitigation

1. Disable Smart Install if not in use: `no vstack`
2. Filter TCP 4786 at the network edge
3. Upgrade to a fixed software release

## Operator detection

Anomalous TCP/4786 connection attempts in syslog. Configuration changes attributed to unknown sources. Unexplained device reloads.

## Reference in netgraph

Linked to fault: `unauthorized_access_attempt`. ConfigManagement Agent flags devices with vstack enabled as drift items requiring review.
```

### `cve_advisories/cve_2018_0156.md`

Smart Install Client memory corruption variant. Same mitigation as above (disable Smart Install, filter at edge).

### `cve_advisories/cve_2019_9512.md`

HTTP/2 vulnerability — Ping/RST flood. Affects multiple vendor implementations. Mitigation: rate-limit HTTP/2 control frames.

### `cve_advisories/cve_2020_3158.md`

Cisco IOS XR Smart Licensing auth bypass. Mitigation: upgrade to patched version, disable Smart Licensing if not used.

---

## License disposition

`data/rag_sources/LICENSE.md`:

```markdown
# RAG Corpus License Disposition

| Source category | License | Disposition |
|---|---|---|
| IETF RFCs (paraphrased summaries) | IETF Trust License | Permitted: paraphrasing for operational reference |
| Vendor docs (paraphrased operator notes) | Per-vendor (not copied verbatim) | Operator-authored summaries; original docs at vendor URLs |
| Internal SOPs | Project-internal | Owned content |
| CVE advisories (quoted from NVD) | Public domain (US) | Quoted with attribution to NVD URL |
| Runbooks | Project-internal | Authored content |

No proprietary vendor documentation is copied verbatim. Operator-authored paraphrased summaries link to original vendor docs.

License audit script: `python scripts/audit_rag_licenses.py` runs on every ingest.
```

---

## Ingestion

```bash
python scripts/ingest_rag_docs.py --purge
```

Walks `data/rag_sources/`, chunks each markdown file per `07-rag_corpus.md` chunking strategy, embeds via T-VEC, upserts into `rag_documents` table.

Idempotent — re-run with `--purge` resets the table and re-ingests cleanly.

Per-file ingest:

```bash
python scripts/ingest_rag_docs.py --source data/rag_sources/runbooks/new_runbook.md
```

---

## Adding new RAG sources

1. Place markdown file under `data/rag_sources/<category>/`
2. Include YAML frontmatter (title, source_type, applicable_vendors, applicable_intents, fault_categories, authoritative, url, references)
3. Run `python scripts/ingest_rag_docs.py --source <path>`
4. License audit: `python scripts/audit_rag_licenses.py`
5. Verify retrieval: `curl -X POST /wiki/rag/retrieve -d '{"query":"...","k":5}'`
6. Update `LICENSE.md` with new source's disposition

---

## Versioning

Each source carries `version` in frontmatter (semver). Updates to a source increment the version. Re-embedding triggered on `content_hash` change.

History preserved in source's own git history (since `data/rag_sources/` is git-tracked alongside the project repo).

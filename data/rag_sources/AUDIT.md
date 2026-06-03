# RAG Source Audit — 2026-06-01

Front-matter + license-header readiness audit for the Iter 7 pgvector
ingest pipeline (`scripts/ingest_rag_docs.py` + `audit_rag_licenses.py`).
Scope: every `*.md` under `data/rag_sources/` except this file and
[LICENSE.md](LICENSE.md).

This file is the deliverable for the side-chat-A audit task booked in
[`docs_netgraph/00-iteration_status.md`](../../docs_netgraph/00-iteration_status.md)
§ Parallel chat ledger. No content was modified — only flagged.

---

## Canonical front-matter schema (proposed)

Inferred from the most-complete row across the corpus (the runbook
category). The proposal is for the Iter 7 ingest loader's Pydantic
model. Adopting it means every category satisfies the same shape;
diverging today is documented in § 4 below.

| Field | Required? | Type | Notes |
|---|---|---|---|
| `title` | yes | str | Display + retrieval-citation surface |
| `source_type` | **yes** | enum `runbook` \| `sop` \| `rfc` \| `cve` \| `vendor_doc` | Used by retrieval router and `audit_rag_licenses.py` |
| `authoritative` | yes | enum `critical` \| `high` \| `medium` \| `low` | Retrieval re-ranking weight |
| `url` | conditional | str | At least one of `url` or `references` must be set |
| `references` | conditional | list[str] | At least one of `url` or `references` must be set; carries license attribution per [LICENSE.md](LICENSE.md) |
| `applicable_vendors` | recommended | list[str] | Filter retrieval by situation device vendor; vendor IDs from `src/sim/vendors/` |
| `applicable_intents` | recommended | list[str] | Filter retrieval by candidate NAPI intent; IDs from `src/napi/intent_catalogue.yaml` |
| `fault_categories` | recommended | list[str] | Filter retrieval by situation fault category; categories from `data/fault_catalogue.json` |
| `slug` | optional | str | Stable retrieval ID independent of filename rename |
| `version` | optional | str | Embedding-cache invalidation key for content edits |
| `last_reviewed` | optional | YYYY-MM-DD | Surface staleness in retrieval cards |

---

## 1 — Blocking gaps (ingest will fail or produce a wrong record)

### 1.1 — `source_type` missing on all 10 runbook files

Runbooks rely on the directory name as an implicit source_type signal,
but every other category sets the field explicitly. The
`audit_rag_licenses.py` matrix in [LICENSE.md](LICENSE.md) keys on
`Source category`, which the ingest loader translates from
`source_type`. Without the field, runbook records will either drop or be
mis-bucketed.

Affected files (add `source_type: runbook`):
- [runbooks/amf_overload_response.md](runbooks/amf_overload_response.md)
- [runbooks/bgp_session_troubleshooting.md](runbooks/bgp_session_troubleshooting.md)
- [runbooks/config_drift_remediation.md](runbooks/config_drift_remediation.md)
- [runbooks/customer_notification_templates.md](runbooks/customer_notification_templates.md)
- [runbooks/ddos_mitigation.md](runbooks/ddos_mitigation.md)
- [runbooks/fiber_cut_response.md](runbooks/fiber_cut_response.md)
- [runbooks/isis_metric_change_procedure.md](runbooks/isis_metric_change_procedure.md)
- [runbooks/lsp_re_signalling.md](runbooks/lsp_re_signalling.md)
- [runbooks/maintenance_window_creation.md](runbooks/maintenance_window_creation.md)
- [runbooks/ospf_adjacency_recovery.md](runbooks/ospf_adjacency_recovery.md)

### 1.2 — Duplicate file across `runbooks/` and `sops/`

`maintenance_window_creation.md` appears under both
[runbooks/maintenance_window_creation.md](runbooks/maintenance_window_creation.md)
and [sops/maintenance_window_creation.md](sops/maintenance_window_creation.md).
Both share the **same** `slug: maintenance-window-creation` in
front-matter. Pgvector upsert keyed on slug would either drop one record
silently or fail uniqueness — depending on key choice in the Iter 7
schema.

The sops-side copy has the runbook-format frontmatter (slug, version,
last_reviewed, applicable_intents) but is missing
`source_type` — so it was likely copied without finishing the
SOP-format conversion. Decision needed:

- Option A — keep the SOP copy, drop the runbook copy, add
  `source_type: sop` to the SOP, give it a SOP-specific slug
  (`sop-maintenance-window-creation`).
- Option B — keep the runbook copy, drop the SOP copy.
- Option C — keep both, change the SOP slug
  (`sop-maintenance-window-creation`).

### 1.3 — `sops/maintenance_window_creation.md` missing `source_type`

Even if option B above wins, this file as-shipped today has no
`source_type` at all; ingest cannot infer it from the runbook-format
frontmatter. Same family of failure as § 1.1.

---

## 2 — License-attribution gaps (block `audit_rag_licenses.py`)

[LICENSE.md](LICENSE.md) row *"Vendor docs (paraphrased operator
notes)"* asserts: *"Operator-authored summaries link to original
vendor docs."* The link must be machine-extractable for the audit
script to pass.

All six vendor docs ship without `url` and without `references` — the
upstream link is at best in the body prose. Adding a `references:` array
with the upstream vendor doc URL (or a citable identifier like
"Cisco IOS XR BGP Configuration Guide 7.10 § Clear BGP") satisfies the
attribution requirement.

Affected files (add a `references:` array — one entry per cited
vendor doc):
- [vendor_docs/cisco_iosxe_interface_recovery.md](vendor_docs/cisco_iosxe_interface_recovery.md)
- [vendor_docs/cisco_iosxr_bgp_clear.md](vendor_docs/cisco_iosxr_bgp_clear.md)
- [vendor_docs/huawei_vrp_displays.md](vendor_docs/huawei_vrp_displays.md)
- [vendor_docs/juniper_junos_commit_confirmed.md](vendor_docs/juniper_junos_commit_confirmed.md)
- [vendor_docs/nokia_sros_md_cli_basics.md](vendor_docs/nokia_sros_md_cli_basics.md)
- Exception: [vendor_docs/ericsson_5g_amf_config.md](vendor_docs/ericsson_5g_amf_config.md) already carries
  `references: ["3GPP TS 23.501 §5.19", "3GPP TS 29.518"]` ✅

---

## 3 — Retrieval-quality gaps (ingest succeeds; retrieval ranks worse)

These are not blocking but degrade retrieval-time filtering. The corpus
will return strictly more rows than it should because filters
(`applicable_vendors`, `applicable_intents`, `fault_categories`) cannot
prune them.

### 3.1 — CVE advisories missing `applicable_vendors`

All four CVE files cite a specific vendor in the title and body but do
not encode it in front-matter:

| File | Likely `applicable_vendors` |
|---|---|
| [cve_advisories/cve_2017_3881.md](cve_advisories/cve_2017_3881.md) | `[cisco_iosxe]` (also Cisco IOS; not modelled) |
| [cve_advisories/cve_2018_0156.md](cve_advisories/cve_2018_0156.md) | `[cisco_iosxe]` (also Cisco IOS; not modelled) |
| [cve_advisories/cve_2019_9512.md](cve_advisories/cve_2019_9512.md) | `[cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]` (HTTP/2 stack — many) |
| [cve_advisories/cve_2020_3158.md](cve_advisories/cve_2020_3158.md) | `[cisco_iosxr]` |

Body-reading needed to confirm vendor coverage on cve_2019_9512 before
landing the field — flag for main-chat review.

### 3.2 — SOPs missing `fault_categories` and `applicable_intents`

[sops/change_approval.md](sops/change_approval.md),
[sops/incident_escalation.md](sops/incident_escalation.md), and
[sops/rollback_procedure.md](sops/rollback_procedure.md) carry only
`title` + `source_type` + `authoritative`. They are universal-scope
SOPs so the absence is defensible — but the ingest loader's filter path
cannot tell "universal" from "missing." Recommend explicit
`fault_categories: [universal]` + `applicable_intents: [universal]` as
sentinel values, or document in the Iter 7 loader that absence means
universal.

### 3.3 — `vendor_docs/*` mostly missing `fault_categories`

Five of six vendor_docs lack `fault_categories`. Suggested fills:

| File | `fault_categories` |
|---|---|
| [vendor_docs/cisco_iosxe_interface_recovery.md](vendor_docs/cisco_iosxe_interface_recovery.md) | `[Physical, L2]` |
| [vendor_docs/cisco_iosxr_bgp_clear.md](vendor_docs/cisco_iosxr_bgp_clear.md) | `[L3 Routing]` |
| [vendor_docs/huawei_vrp_displays.md](vendor_docs/huawei_vrp_displays.md) | `[universal]` (read-only; no specific category) |
| [vendor_docs/juniper_junos_commit_confirmed.md](vendor_docs/juniper_junos_commit_confirmed.md) | `[Configuration]` |
| [vendor_docs/nokia_sros_md_cli_basics.md](vendor_docs/nokia_sros_md_cli_basics.md) | `[universal]` (CLI orientation) |

### 3.4 — Runbook-level gaps

| File | Gap |
|---|---|
| [runbooks/config_drift_remediation.md](runbooks/config_drift_remediation.md) | No `references` array — could cite ITIL config-mgmt practice |
| [runbooks/customer_notification_templates.md](runbooks/customer_notification_templates.md) | No `applicable_vendors` (vendor-agnostic — emit `[universal]` sentinel) and no `references` |
| [runbooks/maintenance_window_creation.md](runbooks/maintenance_window_creation.md) | No `applicable_vendors`, no `fault_categories` |

### 3.5 — SR runbooks (delivered 2026-06-01 in `wiki/default/runbooks/`)

The three SR runbooks (`sr_policy_outage_response.md`,
`flex_algo_plane_recovery.md`, `sid_collision_diagnostic.md`) live under
`wiki/default/runbooks/` not `data/rag_sources/runbooks/`. Iter 7
runtime layer must decide whether to merge `wiki/default/` into
`data/rag_sources/` at ingest time or treat them as parallel corpora.
Recommend: `scripts/seed_wiki.py` symlinks or copies on first ingest so
SR runbooks land in pgvector alongside the rest. Out of scope for this
audit — flagged for the Iter 7 runtime decision.

---

## 4 — Per-category front-matter divergence table

| Field | rfc | cve | runbook | sop | vendor_doc |
|---|---|---|---|---|---|
| `title` | 7/7 | 4/4 | 10/10 | 4/4 | 6/6 |
| `source_type` | 7/7 | 4/4 | **0/10** ❌ | 3/4 ⚠ | 6/6 |
| `authoritative` | 7/7 | 4/4 | 10/10 | 4/4 | 6/6 |
| `url` | 7/7 | 4/4 | 0/10 | 0/4 | 0/6 |
| `references` | 0/7 | 0/4 | 7/10 | 0/4 | 1/6 |
| `url` ∨ `references` | 7/7 | 4/4 | 7/10 | **0/4** ❌ | **1/6** ❌ |
| `applicable_vendors` | 7/7 | **0/4** ❌ | 9/10 | 0/4 | 6/6 |
| `applicable_intents` | 0/7 | 0/4 | 10/10 | 1/4 | 5/6 |
| `fault_categories` | 7/7 | 4/4 | 9/10 | 0/4 | 1/6 |
| `slug` | 0/7 | 0/4 | 10/10 | 1/4 | 0/6 |
| `version` | 0/7 | 0/4 | 10/10 | 1/4 | 0/6 |
| `last_reviewed` | 0/7 | 0/4 | 10/10 | 1/4 | 0/6 |

Legend — ❌ blocks ingest; ⚠ partial coverage; otherwise informational.

---

## 5 — Recommended next step for main chat

Two ingest-readiness bundles, sequenced:

**Bundle A — unblock ingest (mechanical, ~30 min):**
1. Add `source_type: runbook` to all 10 runbook files (§ 1.1)
2. Resolve the duplicate maintenance_window_creation file per options
   A / B / C in § 1.2 + § 1.3
3. Add `references:` (or `url:`) arrays to the five vendor_docs
   missing license attribution (§ 2)

**Bundle B — improve retrieval (judgement, ~1 hour):**
4. Per § 3.1, fill CVE `applicable_vendors` after body-reading
   confirmation
5. Per § 3.2 + § 3.3 + § 3.4, fill the soft-missing fields with
   `[universal]` sentinels where appropriate
6. Decide how the SR runbook corpus under `wiki/default/runbooks/`
   joins the ingest pipeline (§ 3.5)

Side chat A can land Bundle B autonomously (data only). Bundle A § 1.2
needs main-chat alignment on the duplicate-resolution option before any
file move.

---

## 6 — Files audited

- `data/rag_sources/cve_advisories/` — 4 files
- `data/rag_sources/rfc_summaries/` — 7 files
- `data/rag_sources/runbooks/` — 10 files
- `data/rag_sources/sops/` — 4 files
- `data/rag_sources/vendor_docs/` — 6 files
- **31 files total** (LICENSE.md and this AUDIT.md excluded)

Counts cross-check against
`00-iteration_status.md` § Iter 7 (*"10 runbooks, 8 RFC summaries, 6
vendor docs, 4 SOPs, 4 CVE advisories"*) — one discrepancy:
`rfc_summaries/` ships 7 files, not 8. The iter status string should
read *"7 RFC summaries"* — flagged for main chat (single character
correction in iteration_status.md).

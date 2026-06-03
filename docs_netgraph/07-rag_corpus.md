# RAG Corpus

Reference documents embedded for retrieval-augmented reasoning. Distinct from the wiki (case-based memory). Sources include vendor documentation, RFCs, runbooks, and 3GPP specs.

---

## Storage

Postgres table `rag_documents` with `pgvector` index (schema in `data_model.md`). Sources tracked via `source_type` and `source_path` columns.

---

## Source catalogue

```
data/rag_sources/
├── runbooks/
│   ├── bgp_session_troubleshooting.md
│   ├── interface_reset_safety.md
│   ├── ospf_adjacency_recovery.md
│   ├── isis_metric_change_procedure.md
│   ├── lsp_re_signalling.md
│   ├── 5g_amf_overload_response.md
│   ├── fiber_cut_response.md
│   ├── config_drift_remediation.md
│   ├── customer_notification_templates.md
│   └── ddos_mitigation.md
├── rfc_summaries/
│   ├── rfc4271_bgp.md
│   ├── rfc2328_ospf.md
│   ├── rfc1142_isis.md
│   ├── rfc3209_rsvp_te.md
│   ├── rfc5036_ldp.md
│   ├── rfc4090_mpls_frr.md
│   ├── rfc7908_route_leaks.md
│   └── rfc4987_syn_flood.md
├── vendor_docs/
│   ├── cisco_iosxr_bgp_clear.md
│   ├── cisco_iosxe_interface_recovery.md
│   ├── nokia_sros_md_cli_basics.md
│   ├── juniper_junos_commit_confirmed.md
│   ├── huawei_vrp_displays.md
│   └── ericsson_5g_amf_config.md
├── sops/
│   ├── maintenance_window_creation.md
│   ├── rollback_procedure.md
│   ├── incident_escalation.md
│   └── change_approval.md
└── cve_advisories/
    ├── cve_2017_3881.md
    ├── cve_2018_0156.md
    ├── cve_2019_9512.md
    └── cve_2020_3158.md
```

Total target: 40–60 documents in initial corpus. Grows as operators add runbooks.

### Document categories

| `source_type` | Purpose | Authority |
|---|---|---|
| `runbook` | Step-by-step operator playbook | High — usually consulted first |
| `rfc` | Protocol specification summary | High — authoritative for protocol behaviour |
| `vendor_doc` | Vendor-specific command reference | High — authoritative for syntax |
| `sop` | Internal standard operating procedure | High — process-level |
| `cve` | Security advisory | Critical — drives security agent reasoning |

---

## Document format

Each source file is markdown with YAML frontmatter:

```markdown
---
title: BGP Session Troubleshooting Runbook
source_type: runbook
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros]
applicable_intents: [clear_bgp_neighbor, apply_bgp_dampening]
fault_categories: [L3 Routing]
authoritative: high
last_reviewed: 2026-04-12
references:
  - "RFC 4271"
---

# BGP Session Troubleshooting

When a BGP session is stuck in `Idle` or repeatedly transitions...

## Step 1 — Verify reachability
...

## Step 2 — Inspect last error
...

## Step 3 — Clear neighbor
...
```

---

## Chunking strategy

Documents chunked before embedding:

```python
def chunk(doc):
    sections = split_by_markdown_headers(doc.body, max_depth=3)
    chunks = []
    for section in sections:
        if len(section.text) <= 1500:
            chunks.append(section)
        else:
            # Recursive split on paragraphs preserving boundary
            for sub in paragraph_split(section, target=1200, overlap=150):
                chunks.append(sub)
    return chunks
```

Target chunk size: 800–1500 characters. Overlap between sub-chunks: 150 characters. Header context (`## Step 2`) prepended to every chunk to keep semantics local.

---

## Embedding pipeline

```python
def ingest_corpus(root: Path):
    for file in walk(root):
        doc = parse(file)
        chunks = chunk(doc)
        for i, chunk in enumerate(chunks):
            embedding = tvec.encode(chunk.text_with_header)
            upsert_rag(
                source_type=doc.frontmatter.source_type,
                source_path=relative(file, root),
                title=doc.frontmatter.title,
                chunk_index=i,
                content=chunk.text,
                embedding=embedding,
                metadata={
                    "applicable_vendors": doc.frontmatter.applicable_vendors,
                    "applicable_intents": doc.frontmatter.applicable_intents,
                    "fault_categories": doc.frontmatter.fault_categories,
                    "authoritative": doc.frontmatter.authoritative,
                    "references": doc.frontmatter.references,
                }
            )
```

Run via `python scripts/ingest_rag_docs.py [--purge] [--source <path>]`.

---

## Retrieval surface

Distinct from wiki retrieval:

```
POST /wiki/rag/retrieve
Body:
  {
    "query": "How to clear a stuck BGP session on Cisco IOS-XR?",
    "k": 5,
    "filters": {
      "source_type": ["runbook","vendor_doc"],
      "applicable_vendors": ["cisco_iosxr"]
    }
  }
Response:
  [
    {
      "source_path": "vendor_docs/cisco_iosxr_bgp_clear.md",
      "chunk_index": 2,
      "title": "Cisco IOS-XR BGP Clear",
      "content": "...",
      "distance": 0.18,
      "metadata": {...}
    },
    ...
  ]
```

Used by agents in the `prefetch` node — RAG retrieval happens once per agent run, results injected into the LLM context.

---

## Wiki vs RAG distinction

| Aspect | Wiki | RAG |
|---|---|---|
| Source | Auto-generated from resolved cases | Hand-authored references |
| Authority | Hint (low) for provisional, high for golden | High |
| Lifecycle | Decay-aware, lifecycle-managed | Stable; rarely updated |
| Updated by | Wiki Maintainer Agent | Operators (`ingest_rag_docs.py`) |
| Trust gate | Promotion gates | Operator review at ingest time |

Both retrieved per situation. LLM sees both with clear labels:

```
=== From Wiki (past resolved cases) ===
[3 chunks]

=== From References (runbooks/RFCs/vendor docs) ===
[5 chunks]
```

---

## Re-ranking

After top-K vector match, LLM re-rank step (optional, agent-configurable):

```python
def rerank(query, candidates, k=5):
    prompt = build_rerank_prompt(query, candidates)
    response = llm.complete(prompt, schema=RerankSchema)
    return response.ordered_top_k
```

Used when initial K > 5 and candidates span multiple source types. Default: skip rerank, use cosine order.

---

## Corpus refresh

Operators add or update reference docs:

```
# Add a new runbook
edit data/rag_sources/runbooks/new_procedure.md
python scripts/ingest_rag_docs.py --source data/rag_sources/runbooks/new_procedure.md

# Refresh all (recommended after batch updates)
python scripts/ingest_rag_docs.py --purge
```

`--purge` deletes all `rag_documents` rows before re-ingesting. Atomic per chunk; if mid-purge fails, manual recovery via re-run.

---

## Corpus seeding policy

Initial corpus shipped with the project:

- ~10 high-value runbooks covering common fault categories
- ~8 RFC summaries (one per major protocol)
- ~6 vendor command references (one per vendor)
- ~4 SOPs (maintenance window, rollback, escalation, change approval)
- ~4 CVE advisories tied to security faults

Total ~32 documents at first build. Operators expected to grow this over time.

---

## License hygiene

- RFC content used verbatim is fine (IETF RFCs are openly redistributable)
- Vendor documentation must be paraphrased, not copied verbatim, unless under permissive license
- CVE advisories may be quoted from NVD (public domain in the US; check per jurisdiction)
- A `data/rag_sources/LICENSE.md` file lists each source and its license disposition

Audit on every ingest:

```bash
python scripts/audit_rag_licenses.py
```

Reports any document missing a license disposition entry.

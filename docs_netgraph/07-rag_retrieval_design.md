# 07 — RAG Retrieval Design

**Status**: live (corpus ingested 2026-06-01, 196 chunks in pgvector)
**Owner**: Agents process (read), main chat (ingest + retrieval routes),
side chat A (corpus content)

This doc describes how Netgraph's RAG (retrieval-augmented generation)
corpus is structured on disk, chunked + embedded into pgvector, exposed
to agents via a single tool binding + retrieval route, refreshed on
content change, and licensed.

Pairs with:
- `04-data_model.md` § rag_documents — schema source of truth
- `07-wiki_spec.md` § RAG ingest, § Retrieval surface — operational
  shape (this doc explains *why* and *how to extend*)
- ADR-0024 — design choices (embedding dim, IVF tuning, chunker,
  idempotency, auth posture)
- ADR-0019 — zero-cheat boundary (retrieval results are public; they
  inherit no fault truth)
- `data/rag_sources/AUDIT.md` — recurring corpus-quality findings
- `data/rag_sources/LICENSE.md` — license disposition per category

The scope here is the **reference-doc retrieval corpus** under
`data/rag_sources/`. The *case wiki* (agent-authored situation +
pattern + golden pages under `wiki/default/`) is the sibling surface
covered separately in `07-wiki_spec.md`. Both share the same T-VEC
encoder and the same pgvector substrate, but they serve different
purposes (RAG = operator-licensed reference material; case wiki =
agent-authored institutional memory).

---

## 1. Corpus structure

The corpus lives under `data/rag_sources/`, organised by **source
category** at the directory level. The directory name *is* the
authoritative source-type assignment — both
`scripts/audit_rag_licenses.py:34` and
`scripts/ingest_rag_docs.py:42-48` use the same
`SOURCE_TYPE_BY_DIR` mapping:

```
data/rag_sources/
├── LICENSE.md                 ← license disposition table (not ingested)
├── AUDIT.md                   ← corpus-quality audit log (not ingested)
├── runbooks/                  → source_type = "runbook"
├── rfc_summaries/             → source_type = "rfc"
├── vendor_docs/               → source_type = "vendor_doc"
├── sops/                      → source_type = "sop"
└── cve_advisories/            → source_type = "cve"
```

The five categories map 1:1 to the `rag_documents.source_type` CHECK
constraint
(`migrations/postgres/versions/20260601_0004_wiki_and_rag_embeddings.py:31-33`).
Adding a new category requires:

1. A new directory under `data/rag_sources/<new_kind>/`
2. A new entry in `SOURCE_TYPE_BY_DIR` in both the audit + ingest
   scripts
3. A new value in the CHECK constraint (Alembic migration)
4. A new entry in `data/rag_sources/LICENSE.md` covering the new
   category's license disposition

The corpus count as of 2026-06-01 (per Side-A AUDIT.md +
`scripts/ingest_rag_docs.py` dry-run):

| Category | Files | Purpose |
|---|---:|---|
| `runbooks/` | 10 | Step-by-step operator playbooks for known fault classes (BGP session troubleshooting, DDoS mitigation, fibre-cut response, etc.) |
| `rfc_summaries/` | 7 | Paraphrased operator-facing summaries of routing + transport RFCs (BGP-4, OSPFv2, IS-IS, RSVP-TE, LDP, MPLS-FRR, route leaks, SYN flood) |
| `vendor_docs/` | 6 | Paraphrased operator notes for vendor CLI behaviour (Cisco IOS-XE / IOS-XR, Nokia SR-OS MD-CLI, Juniper Junos commit confirmed, Huawei VRP displays, Ericsson 5G AMF) |
| `sops/` | 4 | Internal standard operating procedures (rollback, incident escalation, change approval, change window creation) |
| `cve_advisories/` | 4 | NVD-cited CVE advisories relevant to in-scope vendors |

Total: 31 files → **196 chunks** in `rag_documents` (per Iter 7
ingest run, 2026-06-01).

### What does NOT live here

- **Agent-authored situation pages** → `wiki/default/situations/` (case
  wiki; covered by `07-wiki_spec.md`).
- **Pattern + golden pages** → `wiki/default/patterns/` +
  `wiki/default/golden/` (case wiki).
- **Vendor configuration templates** (Jinja2 sources for NAPI render)
  → `src/napi/templates/` (operational artifacts, not retrieval
  context).
- **Vendor command grammars** (sim-side syntax models) →
  `src/sim/vendors/*_sr_grammar.yaml` (sim-only).
- **Per-vendor syslog templates** → `data/fault_catalogue.json` +
  `src/sim/scenarios/*.py` (sim-side ground truth — must not enter the
  RAG corpus, per ADR-0019).

The zero-cheat boundary applies at the corpus boundary: nothing under
`src/sim/` is mirrored into `data/rag_sources/`, even when the
underlying knowledge (e.g. SR Policy mechanics) overlaps. RFC summaries
and vendor docs in `rag_sources/` are operator-authored paraphrases of
public material; they hold no sim ground truth.

---

## 2. Front-matter convention

Every Markdown file under `data/rag_sources/` carries YAML front-matter
at the top, in the standard `---` ... `---` envelope. The lint script
(`scripts/audit_rag_licenses.py`) blocks ingest on missing front-matter,
missing `title`, or mismatched `source_type`.

Minimum required fields (per
`scripts/audit_rag_licenses.py:42` + AUDIT.md follow-up batch):

```yaml
---
title: <human-readable title — appears at the top of every chunk>
source_type: <runbook | rfc | vendor_doc | sop | cve>
---
```

Recommended additional fields (set on the existing corpus, used as
retrieval filters + provenance):

| Field | Purpose | Example |
|---|---|---|
| `slug` | Stable identifier across renames; used by AUDIT.md to detect duplicate-slug collisions across directories | `5g-amf-overload-response` |
| `version` | Author-maintained corpus content version (independent of git) | `1.0` |
| `last_reviewed` | Date the author last validated the content against the cited sources | `2026-05-27` |
| `applicable_vendors` | List of vendor IDs this content applies to; used by agent post-validate when narrowing retrieval | `[cisco_iosxe, nokia_sros]` |
| `applicable_intents` | List of NAPI intent IDs (from `01-intent_catalogue.yaml`) the content guides | `[apply_sr_policy]` |
| `fault_categories` | List of fault-category strings (the ones used in `02-fault_catalogue_seed.md`) | `["L3 Routing", "5G Core"]` |
| `authoritative` | One of `high \| medium \| low` — the author's confidence the content is canonical | `high` |
| `references` | List of citations (RFC numbers, vendor Configuration Guide chapters, NVD URLs) the content paraphrases or quotes; **required for any vendor-doc or RFC-summary file** per AUDIT.md fix batch | `["RFC 4271", "Cisco IOS-XR BGP Config Guide § 4"]` |
| `url` | Single canonical upstream URL (when `references` would only have one entry) | `https://www.rfc-editor.org/rfc/rfc4271` |

The directory determines `source_type` authoritatively; if a file's
front-matter `source_type` disagrees with its directory, the lint
script flags it and the ingest script trusts the directory (per
`scripts/ingest_rag_docs.py:131-133`).

The front-matter is stripped during chunking
(`scripts/ingest_rag_docs.py:67-79` + `:115-123`); it does not flow
into the embedded text. Front-matter is preserved verbatim in
`rag_documents.metadata` (under the `front_matter` key) so agents can
read provenance at retrieval time without re-fetching the source file.

---

## 3. Chunking + embedding pipeline

The pipeline lives at `scripts/ingest_rag_docs.py`. End-to-end:

```
data/rag_sources/**/*.md
        │
        ▼  scripts/audit_rag_licenses.py   (license + front-matter gate)
        ▼  scripts/ingest_rag_docs.py
        │     1. read file
        │     2. strip front-matter
        │     3. chunk_markdown(text, title=…) →
        │          a. _split_on_headings  (heading boundaries)
        │          b. _sub_split          (paragraph aware,
        │                                  CHUNK_MAX_CHARS = 1500)
        │          c. drop chunks shorter than CHUNK_MIN_CHARS = 100
        │          d. prepend "# {title}\n\n" to every chunk
        │     4. SHA-256 each chunk → content_hash
        │     5. query existing (source_path, chunk_index, content_hash)
        │     6. encode_batch only chunks whose hash changed
        │     7. UPSERT into rag_documents with ON CONFLICT
        ▼
pgvector: rag_documents
   ├── source_type, source_path, title, chunk_index
   ├── content (the chunk text)
   ├── content_hash (SHA-256, drives re-ingest short-circuit)
   ├── embedding VECTOR(768)  ← T-VEC output
   ├── metadata JSONB         ← {source_path, front_matter}
   └── ingested_at TIMESTAMPTZ
```

The chunker has two passes (per ADR-0024 § 3):

1. **Heading boundaries first** — `_split_on_headings`
   (`scripts/ingest_rag_docs.py:82-94`) splits on
   `^#{1,6}\s+` lines. Each markdown section becomes one candidate
   chunk.
2. **Paragraph sub-split** — `_sub_split`
   (`scripts/ingest_rag_docs.py:97-112`) runs only when a section
   exceeds `CHUNK_MAX_CHARS = 1500`. Paragraphs (`\n\s*\n`) are joined
   greedily until the buffer would exceed the cap; then flushed.

Both constants live at `scripts/ingest_rag_docs.py:50-51`:

```python
CHUNK_MAX_CHARS = 1500   # sentence-transformer ~256-token budget
CHUNK_MIN_CHARS = 100    # below this, drop the chunk (noise)
```

ADR-0024 explains the choice of values: 1500 chars keeps each chunk
inside the T-VEC encoder's effective context window
(`sentence-transformers` default `max_seq_length = 256` tokens);
shorter than 100 chars typically produces noise (lone H6 headings,
empty "Notes:" sections).

Every chunk is **prefixed with the page title**
(`scripts/ingest_rag_docs.py:122` — `f"# {title}\n\n{sub}"`). The
title is read from `front_matter["title"]` (falling back to the
filename title-cased; line 137). Title prepending is the standard RAG
practice from Lewis et al. 2020 § 3.2 (passage prefixing) — it gives
the encoder enough scope context to separate two same-named sections
across different parent runbooks.

Embedding: **T-VEC** via `src/agents/embeddings/tvec.py` →
`encode_batch(texts: list[str]) -> list[list[float]]`. The encoder is
selectable via `EMBEDDING_BACKEND` env var:

- `tvec` → real `sentence-transformers` model load of
  `settings.embedding_model_id`. Production setting.
- `pseudo` (default) → deterministic SHA-512-derived 768-dim unit
  vectors. CI + dev-laptop setting. Semantic-meaningless, shape-correct.

Both backends produce L2-normalised 768-dim vectors. The schema
guardrail at `scripts/ingest_rag_docs.py:191-194` raises
`RuntimeError` if any chunk's vector dim ≠ 768, catching encoder
swaps before partial rows can land.

---

## 4. Retrieval surface

Two layers expose retrieval to the rest of the system.

### 4.1 HTTP route — `POST /rag/retrieve`

Lives at `src/agents/wiki/routes.py:41-49`. Request:

```json
POST /rag/retrieve
{
  "query": "BGP session keeps dropping after maintenance window",
  "k": 5,
  "source_types": ["runbook", "rfc"]
}
```

- `query` — required, ≥ 1 char.
- `k` — optional, default 5, max 20 (per
  `src/agents/wiki/routes.py:26`).
- `source_types` — optional filter; restricts results to one or more
  of `runbook | rfc | vendor_doc | sop | cve`. When omitted, all
  categories are searched.

Response:

```json
{
  "count": 5,
  "items": [
    {
      "id": "…uuid…",
      "source_type": "runbook",
      "source_path": "data/rag_sources/runbooks/bgp_session_troubleshooting.md",
      "title": "BGP Session Troubleshooting",
      "chunk_index": 3,
      "content": "# BGP Session Troubleshooting\n\n## Diagnosis sequence …",
      "metadata": {
        "source_path": "data/rag_sources/runbooks/bgp_session_troubleshooting.md",
        "front_matter": {
          "title": "BGP Session Troubleshooting",
          "applicable_vendors": ["cisco_iosxr", "nokia_sros"],
          "references": ["RFC 4271"]
        }
      },
      "distance": 0.213
    }
    /* … */
  ]
}
```

`content` is **truncated at 800 chars** at the retrieval layer
(`src/agents/wiki/retrieval.py:133-135`) before being returned to
agents — the LLM context budget is the binding constraint, not the
embedded chunk size. Full chunk content is always available by
`source_path` + `chunk_index` if an agent needs it.

`distance` is cosine distance (`embedding <=> query_vec`), so smaller
is more similar. The query SQL is:

```sql
SELECT id, source_type, source_path, title, chunk_index, content,
       metadata,
       embedding <=> '<query_vec>'::vector AS distance
FROM rag_documents
WHERE source_type = ANY(:source_types)   -- optional filter
ORDER BY distance ASC
LIMIT :k;
```

Filters are applied as SQL `WHERE` before the vector ranking so the
IVF-flat index can still be used (per
`src/agents/wiki/retrieval.py:11`).

Auth: today, `X-Inter-Service-Key` header injected by the agents'
internal HTTP client (`src/agents/tools/_clients.py:29` per
`04-tenant_propagation.md`). Iter 14 will add `Authorization: Bearer`
acceptance per RFC 6750 + ADR-0024 § 6 when the operator UI surfaces a
direct retrieval search.

### 4.2 Agent tool binding — `rag.retrieve`

Lives at `src/agents/tools/rag_tools.py:12-50`. Tool declaration
(LiteLLM/OpenAI-compatible JSON schema):

```json
{
  "name": "rag.retrieve",
  "description": "Top-K RAG documents (RFCs, vendor SR Config Guides, SOPs, CVE advisories, SR runbooks).",
  "parameters": {
    "type": "object",
    "required": ["query"],
    "additionalProperties": false,
    "properties": {
      "query":  { "type": "string" },
      "k":      { "type": "integer", "minimum": 1, "maximum": 20, "default": 5 }
    }
  }
}
```

Note that `source_types` is NOT in the LLM-facing schema today (only
`query` + `k`), per `src/agents/tools/rag_tools.py:39-47`. The agent
side relies on T-VEC ranking to surface the right source type rather
than asking the LLM to pre-filter. If retrieval quality regressions
appear under load (e.g. CVEs drowning out runbooks), the
`source_types` parameter can be added to the LLM tool schema in a
backwards-compatible way.

The tool wrapper accepts `scope_devices` as an internal-only kwarg
(`src/agents/tools/rag_tools.py:17`) for symmetry with twin tools, but
*discards* it (`del scope_devices` on line 21). RAG content is not
device-scoped — a runbook on BGP applies regardless of which device is
in the operator's scope chip. The wrapper signature keeps the door
open should per-tenant corpus partitioning land in a later iter.

---

## 5. How agents use it

`RAG_TOOLS` is bound to **seven of the seven** agent pipelines today
(per Iter 6 landing). The asks differ by agent; the binding is the
same.

| Agent | Source | Typical usage |
|---|---|---|
| **Troubleshooting** | `src/agents/troubleshooting/agent.py:12 + 30` | Pulls runbooks + RFC summaries to ground hypothesis. "BGP session flap on EDGE-PAR-01 — what does the runbook say about hold-timer mismatches?" |
| **Customer Ops** | `src/agents/customer_ops/agent.py:23 + 72` | Pulls SOPs + customer-notification templates. "What's the customer-comms playbook when we cross the 5G_BACKHAUL SLA threshold?" |
| **Planning** | `src/agents/planning/agent.py:15 + 26` | Pulls RFC summaries + vendor docs for algorithm-context grounding. Per Side-A T3, the planning prompt has a § Algorithm context block that names the four planning algorithms (Yen's k-shortest, sellable-bandwidth solver, overlap detection, upgrade roadmap); RAG retrieval supplies the textbook references. |
| **Config Mgmt** | `src/agents/config_mgmt/agent.py:10 + 21` | Pulls vendor_docs (CLI syntax) + SOPs (change approval) before proposing a NAPI render. |
| **Wiki Maintainer** | `src/agents/wiki_maintainer/agent.py:13 + 24` | Reads runbooks + RFC summaries when promoting situation pages → patterns. The maintainer never *writes* into `data/rag_sources/`; it reads to enrich agent-authored wiki content. |
| **Capacity (Predictive)** | `src/agents/capacity/agent.py:11 + 22` | Pulls RFC summaries + vendor docs when answering capacity-headroom + upgrade-roadmap questions. |
| **Prediction** | `src/agents/prediction/agent.py:9 + 20` | Pulls runbooks + CVE advisories when surfacing predicted incident risk. CVE source_type fires the "known vulnerability could explain this prediction" hypothesis path. |

The Path / SellableBandwidth / Narration specialists landed by Side-A
2026-06-01 (Iter 12 prompt bundles) do **not** bind RAG today — they
operate on twin data, not reference docs. If specialist hallucination
appears under review, RAG binding is the additive next step.

**D5 scope discipline** (per ADR-0023 § 2): RAG retrieval is not
device-scoped, so D5 `scope_devices` containment does *not* apply to
RAG hits — a runbook hit can name devices the operator's scope chip
doesn't include, because the runbook is content authored generically.
The agent prompt is responsible for filtering RAG content down to the
scoped device set in its reasoning narration.

---

## 6. Licensing

Authoritative reference: `data/rag_sources/LICENSE.md`. The table:

| Source category | License | Disposition |
|---|---|---|
| IETF RFCs (paraphrased summaries) | IETF Trust License | Permitted: paraphrasing for operational reference |
| Vendor docs (paraphrased operator notes) | Per-vendor (not copied verbatim) | Operator-authored summaries; original docs at vendor URLs |
| Internal SOPs | Project-internal | Owned content |
| CVE advisories (quoted from NVD) | Public domain (US) | Quoted with attribution to NVD URL |
| Runbooks | Project-internal | Authored content |

The hard rule: **no proprietary vendor documentation is copied
verbatim**. Vendor-docs entries are operator-authored paraphrases that
link to original vendor docs via the `references` front-matter field
(per the Side-A AUDIT.md follow-up batch, every vendor_doc file now
has a `references` array citing the specific Configuration Guide
chapter it paraphrases).

The license audit lives at `scripts/audit_rag_licenses.py`. It runs:

- Before every ingest (manual or scheduled).
- On the weekly lint pass (§ 7 below).

Exits non-zero if any file is missing front-matter, `title`, or
`source_type` derived from the directory matches. The fuller checks
(every vendor_doc has `references`; every CVE has
`applicable_vendors`) are tracked as enhancements in the AUDIT.md
findings.

Adding a new source category requires an updated LICENSE.md row + an
explicit license-disposition decision before the directory exists. The
ingest script's hard `SOURCE_TYPE_BY_DIR` mapping is the second
gate — an un-mapped directory's files are silently skipped, so a new
category that lacks both the LICENSE.md row and the mapping entry
won't accidentally embed.

---

## 7. Refresh policy

Refresh is driven by **content change**, not by clock-time alone. Two
mechanisms in series:

### 7.1 `content_hash` short-circuit (per-file)

When `scripts/ingest_rag_docs.py` runs (manually or scheduled), for
each chunk it computes SHA-256 of the chunk body
(`scripts/ingest_rag_docs.py:126-127`) and compares against the
existing `rag_documents.content_hash` for the same
`(source_path, chunk_index)` (lines 174-185). If the hash matches,
the script *skips the T-VEC encode and the UPSERT entirely* — no work
is done. On a no-op re-ingest of the 196-chunk corpus, all 196 chunks
short-circuit and the script returns in well under a second.

This is the same idempotency pattern documented in
`07-wiki_spec.md:412-414` (case wiki side) — both surfaces share the
hash-short-circuit approach so the engineering primitives stay
consistent.

### 7.2 Weekly lint pass (corpus-wide)

The wiki lint scheduler (per `07-wiki_spec.md` § lint rules; runtime
landing pending in Iter 7) runs weekly and:

1. Re-runs `scripts/audit_rag_licenses.py` — flags any files that
   regressed on the license/front-matter gate.
2. Re-runs `scripts/ingest_rag_docs.py` — content-hash short-circuit
   means only drifted chunks re-embed; new files (e.g. a fresh
   runbook landed during the week) get embedded; deleted files
   leave orphan chunks in `rag_documents` (cleanup is a deliberate
   manual step, not an automated DELETE, to avoid mass-loss on a
   misconfigured run).
3. Re-emits any AUDIT.md findings to `wiki/meta/failures-log.md`
   per `07-wiki_spec.md:341-342` (`lint_contradiction` /
   `lint_orphan`).

The cadence is **weekly**, not nightly, because the corpus is
operator-authored at human pace (low write rate; tens of edits per
week at peak) and the encoder cost matters only when the model
changes. A model change (`EMBEDDING_BACKEND=tvec` model swap) is a
manual full re-ingest, not a weekly-scheduled one.

### 7.3 What is NOT re-fetched

The corpus is *never* re-fetched from upstream URLs. Vendor doc
content is paraphrased operator-authored material; refreshing it
against the live vendor URL would risk pulling in proprietary text
verbatim (violating the LICENSE.md disposition). Updating a vendor_doc
to reflect a new vendor release is a human-authored Markdown edit, not
an automated re-scrape.

RFC summaries are similarly paraphrased; RFC text is freely
redistributable under the IETF Trust License but our summaries are
operator-facing condensations, not RFC copies. Updating an RFC summary
when the RFC is obsoleted is a human-authored edit.

---

## 8. Operational gotchas

A short list of things that have bitten or are likely to bite:

1. **Orphan chunks after a rename.** The unique constraint is
   `(source_path, chunk_index)`. If a file is renamed
   (e.g. `maintenance_window_creation.md` → `change_window_creation.md`
   per Side-A T1), the old `source_path` rows stay in `rag_documents`
   until a manual `DELETE WHERE source_path = '<old>'`. The ingest
   doesn't auto-prune. Watch AUDIT.md for duplicate-slug findings
   after renames.
2. **Front-matter parse errors silently strip metadata.** If the YAML
   front-matter fails to parse, both the audit script and the ingest
   script fall back to an empty dict
   (`scripts/ingest_rag_docs.py:73-78`). The chunk still embeds but
   loses `applicable_vendors` / `references` / etc. Watch the audit
   script's exit code, not just the ingest counts.
3. **Pseudo-backend embedding is semantic-meaningless.** A test that
   asserts "querying for 'BGP' returns the BGP runbook first" passes
   under real T-VEC and fails under pseudo. Gate semantic tests on
   `get_tvec_client().backend == "tvec"`; gate shape tests on either.
4. **CHUNK_MAX_CHARS truncates silently if breached.** Section larger
   than 1500 chars without paragraph breaks (e.g. a single long
   pre-formatted block) yields one oversized chunk that the encoder
   truncates internally. The trailing content's semantic contribution
   is lost. If retrieval quality on long-section content regresses,
   adding a fenced-code-block-aware sub-splitter is the additive next
   step.
5. **Distance is cosine, smaller-is-better.** Some agent prompts
   accidentally rank ascending vs descending; the convention here is
   that `items` is *already* sorted ascending by `distance`. The
   first item is the closest match.
6. **`source_types` is filterable on the route but not on the LLM
   tool.** If a specific agent needs to constrain to one category
   (e.g. Wiki Maintainer to runbooks only), the wrapper at
   `src/agents/tools/rag_tools.py:12` accepts the kwarg already — only
   the LLM-facing declaration would need to learn it.

---

## 9. References

- `docs_netgraph/04-data_model.md` § rag_documents (schema)
- `docs_netgraph/07-wiki_spec.md` § RAG corpus, § Retrieval surface,
  § lint rules
- `docs_netgraph/adr/0024-pgvector-tvec-retrieval.md` (design choices)
- `docs_netgraph/adr/0023-iter6-agent-runtime-choices.md` § 2 (D5/D6
  interplay; not enforced on RAG hits but documented for symmetry)
- `docs_netgraph/adr/0019-internal-truth-channel.md` (zero-cheat
  boundary — RAG corpus holds no sim ground truth)
- `data/rag_sources/LICENSE.md` (license disposition table)
- `data/rag_sources/AUDIT.md` (corpus-quality audit log; Side-A
  2026-06-01 batch fix landed)
- `scripts/audit_rag_licenses.py` (front-matter + license gate)
- `scripts/ingest_rag_docs.py` (chunk + embed + UPSERT)
- `src/agents/embeddings/tvec.py` (T-VEC client + pseudo fallback)
- `src/agents/wiki/retrieval.py` (cosine retrieval SQL)
- `src/agents/wiki/routes.py` (`POST /rag/retrieve`)
- `src/agents/tools/rag_tools.py` (`rag.retrieve` LLM tool binding)
- Lewis, P. et al. 2020. "Retrieval-Augmented Generation for
  Knowledge-Intensive NLP Tasks". NeurIPS 2020. § 3.2 passage
  prefixing — title prepending rationale.
- Reimers, N. & Gurevych, I. 2019. "Sentence-BERT: Sentence Embeddings
  using Siamese BERT-Networks". EMNLP 2019. — encoder contract for
  T-VEC.
- pgvector docs — IVF-flat tuning + `vector_cosine_ops`
  (https://github.com/pgvector/pgvector#indexing).
- RFC 6750 — Bearer-token auth pattern for Iter 14 operator-direct
  retrieval surface.

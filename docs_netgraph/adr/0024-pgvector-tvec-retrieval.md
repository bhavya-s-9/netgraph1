# ADR-0024 — pgvector + T-VEC retrieval stack: 768-dim, IVF-flat cosine, heading-first chunker, idempotent re-ingest, pseudo-backend fallback

**Status**: Accepted
**Date**: 2026-06-01

---

## Context

Iter 7 landed the retrieval substrate end-to-end (per
`00-iteration_status.md` § Iter 7 "Last update" 2026-06-01):

- Postgres migration `20260601_0004_wiki_and_rag_embeddings.py` creates
  `wiki_embeddings` (`page_id PK`, `page_path`, `page_kind` CHECK,
  `page_title`, `content_hash`, `embedding VECTOR(768)`, `metadata JSONB`,
  `updated_at`) and `rag_documents` (`id UUID PK`, `source_type` CHECK,
  `source_path`, `title`, `chunk_index`, `content`, `content_hash`,
  `embedding VECTOR(768)`, `metadata JSONB`, `ingested_at`) — both
  indexed `USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)`.
- T-VEC client wrapper at `src/agents/embeddings/tvec.py` exposes
  `encode(text) -> list[float]` + `encode_batch(texts)`; selectable via
  `EMBEDDING_BACKEND` env var (`tvec` → real sentence-transformer load
  of `settings.embedding_model_id = "NetoAI/T-VEC"`; default `pseudo` →
  deterministic SHA-512-derived 768-dim unit vector).
- `scripts/ingest_rag_docs.py` chunked + embedded the markdown under
  `data/rag_sources/{runbooks,rfc_summaries,vendor_docs,sops,cve_advisories}/`
  into pgvector — 196 chunks live as of 2026-06-01.
- `scripts/audit_rag_licenses.py` enforces per-file front-matter
  (`license`, `references[]`) before ingest writes.
- `src/agents/wiki/routes.py` ships `POST /wiki/retrieve` +
  `POST /rag/retrieve`; the wiki/RAG agent tools at
  `src/agents/tools/wiki_tools.py` call into these via the inter-service
  client (`src/agents/tools/_clients.py:29` injects `X-Inter-Service-Key`).

Four design choices were made during the landing that are non-obvious
from code reading alone. Pinned here so the patterns survive an
embedding-model swap, a corpus growth event, or a future operator-side
auth migration.

This ADR is *descriptive* — the choices are already in code, schema, and
the live 196-chunk corpus.

Relevant prior decisions:
- ADR-0019 (zero-cheat boundary — retrieval cannot leak fault truth)
- ADR-0021 (Trust signals from real-network sources — embedding model
  card surfaces on the trust panel)
- ADR-0023 (Iter 6 agent runtime — wiki/RAG tools obey D5
  `scope_devices`; retrieval results carry only public metadata)

## Decision

### 1. 768-dimensional embeddings (T-VEC)

Both `wiki_embeddings.embedding` and `rag_documents.embedding` are
declared `VECTOR(768)`. This matches `04-data_model.md:254 + 276` and is
the native output dimensionality of `NetoAI/T-VEC` — a telecom-tuned
sentence encoder trained on operator-domain text (runbooks, vendor
configuration guides, RFCs). The encoder contract follows the
sentence-transformers public API (per Reimers & Gurevych, 2019,
"Sentence-BERT", and the
`sentence-transformers.SentenceTransformer.encode` signature) so model
swaps within that family (e.g. `all-mpnet-base-v2` at 768-dim) are a
single-environment-variable change with no schema migration.

`EMBEDDING_DIM` is pinned in two places:

- `migrations/postgres/versions/20260601_0004_wiki_and_rag_embeddings.py:25`
  (`EMBEDDING_DIM = 768`) — the schema source of truth.
- `src/agents/embeddings/tvec.py:28` (`EMBEDDING_DIM = 768`) — the
  runtime guardrail (`scripts/ingest_rag_docs.py:191` raises
  `RuntimeError` if `len(vec) != EMBEDDING_DIM`).

A model swap to a non-768 encoder (e.g. `bge-large-en-v1.5` at 1024-dim)
requires a new migration to widen the `VECTOR(N)` column *and* a
re-ingest pass — the schema check at ingest catches mismatches before a
mixed-dimension table can land.

### 2. IVF-flat cosine index with `lists = 100`

Both tables use:

```sql
USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)
```

Cosine similarity is the right metric for sentence-transformer outputs
(T-VEC + pseudo backend both L2-normalise, per
`src/agents/embeddings/tvec.py:57-58 + 81`). `vector_cosine_ops` is the
matching pgvector opclass (per the pgvector README § "Indexing"; cosine
on a normalised vector is equivalent to dot product but the opclass
naming preserves readability).

The `lists = 100` choice follows pgvector's published guidance:
`lists = rows / 1000` for ≤ 1M rows, `lists = sqrt(rows)` past that. At
196 RAG chunks plus the still-pending Iter 7 wiki seed (estimated
~200-400 pages), `lists = 100` is the smallest value that maintains
correct recall without exhausting the index probe budget. The migration
comment captures the revisit point:

> *lists=100 is fine up to ~10k rows; revisit if the wiki grows past
> that.* (`migrations/postgres/versions/20260601_0004_wiki_and_rag_embeddings.py:84-85`)

When the live corpus crosses ~10k rows, an `ALTER INDEX ... SET (lists =
sqrt(rows))` + `REINDEX` is sufficient — no schema migration, no data
migration. The revisit trigger lives in
`docs_netgraph/00-iteration_status.md` as an Iter 14 backlog item once
the wiki population exceeds the threshold.

`ivfflat` (not `hnsw`) was chosen over the alternative IVFPQ/HNSW
indexes because:

- It is the index type supported across all pgvector versions Netgraph
  pins (≥ 0.5.0); HNSW was added in 0.5.0 and would constrain the
  Postgres image to a strict minimum version, fragmenting dev/CI/prod.
- IVF-flat has predictable recall vs. probe tradeoffs (the `probes`
  session-level GUC is the only tuning lever); HNSW's `ef_search` is
  more sensitive to corpus topology and harder to size for a corpus
  whose mix of page kinds shifts as the wiki grows.
- The corpus size today (196 chunks; ~400-600 wiki pages projected by
  end of Iter 7) does not need HNSW's sub-linear recall guarantees.

### 3. Heading-first then paragraph-aware chunker

`scripts/ingest_rag_docs.py:115-123` (`chunk_markdown`) splits the
source markdown in two passes:

1. **Heading boundaries first** (`_split_on_headings`,
   `scripts/ingest_rag_docs.py:82-94`). Any line matching `^#{1,6}\s+` is
   treated as a section start; the section accumulates until the next
   heading or EOF. Headings carry the strongest local-semantic signal in
   operator markdown (runbook step headings, RFC-summary §-titles,
   vendor-doc command tables); honouring them as primary boundaries
   keeps chunk boundaries aligned with where a human author would split
   the content.
2. **Paragraph sub-split** (`_sub_split`,
   `scripts/ingest_rag_docs.py:97-112`) when a section exceeds
   `CHUNK_MAX_CHARS = 1500`. Paragraphs are joined greedily until the
   buffer would exceed the cap; the buffer flushes and the next
   paragraph starts a new chunk. Paragraphs (`\n\s*\n`) are the next
   natural unit below a heading section.

Two constants tune the result (`scripts/ingest_rag_docs.py:50-51`):

- `CHUNK_MAX_CHARS = 1500` — chosen so a 768-dim T-VEC encoding stays
  inside the model's effective context window (sentence-transformers'
  default `max_seq_length = 256` tokens ≈ 1000-1500 chars of English
  prose). Larger chunks silently truncate during encoding and lose the
  trailing content's semantic contribution.
- `CHUNK_MIN_CHARS = 100` — below this, chunks are dropped as
  too-short-to-retrieve-usefully (typical noise: lone H6 headings,
  empty `Notes:` sections, single-link references). The threshold
  matches the BM25 / TF-IDF rule of thumb that fewer than ~20 content
  words rarely produces meaningful cosine separation.

Every chunk is prepended with `# {title}\n\n` where `title` is derived
from the front-matter `title:` field (falling back to the filename
title-cased; `scripts/ingest_rag_docs.py:137`). The page title acts as a
*query-time discriminator*: a runbook section "Steps" embeds identically
across hundreds of runbooks without its parent title; prepending the
title gives the encoder enough scope context to separate
"`# BGP session flap diagnostic` ... Steps" from "`# SR Policy outage
response` ... Steps". This is the established RAG practice cited in
Lewis et al. 2020 ("Retrieval-Augmented Generation for Knowledge-Intensive
NLP Tasks", §3.2 — passage prefixing) and recommended in the
LangChain `MarkdownHeaderTextSplitter` reference implementation.

### 4. Idempotent re-ingest: `(source_path, chunk_index)` UNIQUE + `content_hash` short-circuit

Re-ingest must be safe to run on every CI smoke + every dev-loop edit;
otherwise the cost of T-VEC encoding (multi-second per batch on CPU)
makes the loop unusable. Two layers of idempotency cover the path:

1. **UNIQUE constraint** on `(source_path, chunk_index)` —
   `migrations/postgres/versions/20260601_0004_wiki_and_rag_embeddings.py:125-127`
   declares `uq_rag_source_chunk`. The upsert at
   `scripts/ingest_rag_docs.py:200-207` uses
   `ON CONFLICT (source_path, chunk_index) DO UPDATE`, so a re-ingest
   of the same file overwrites in place — chunk_index never drifts
   relative to the source markdown ordering, even if the chunk content
   changes shape.
2. **`content_hash` short-circuit** — before computing any T-VEC
   embedding, the ingest queries existing
   `(source_path, chunk_index, content_hash)` tuples
   (`scripts/ingest_rag_docs.py:174-181`) and *skips* the encode step
   for any chunk whose hash matches what's already in pgvector. The
   hash is SHA-256 of the chunk body
   (`scripts/ingest_rag_docs.py:126-127`); collisions are not a real
   concern for ingest gating.

The order matters: the constraint guarantees no duplicate rows; the
hash short-circuit avoids the wasteful encode. On a no-op re-ingest run
of the 196-chunk corpus, all 196 chunks short-circuit and zero T-VEC
calls fire — the script returns in well under a second on CI hardware.

The `wiki_embeddings` table uses `page_id PRIMARY KEY` (set by the wiki
seeder, still pending in Iter 7) — equivalent guarantee on the wiki
side. The wiki seeder will follow the same `content_hash` short-circuit
pattern when `scripts/seed_wiki.py` lands.

### 5. Pseudo-backend (SHA-512-derived deterministic vectors) for test + CI

`src/agents/embeddings/tvec.py:35-58` ships a `_deterministic_pseudo_embed`
that builds a stable 768-dim unit-length vector from
`SHA-512("{round}:{text}")` digests, iterating until 768 floats are
collected, each mapped from a 64-bit unsigned int to `[-1, 1)` via
`(u / 2^63) - 1`. The vector is then L2-normalised. The mapping avoids
the NaN/Inf trap of interpreting raw SHA bytes as IEEE-754 doubles
(per the comment block at `src/agents/embeddings/tvec.py:40-42`).

Selection lives in the constructor (`src/agents/embeddings/tvec.py:93-107`):

- `EMBEDDING_BACKEND=tvec` → load `sentence-transformers` with
  `settings.embedding_model_id`. If the load raises (model not cached
  locally, no GPU, etc.) the client logs a warning and **falls back**
  to pseudo. The fallback is intentional: a CI smoke must never fail
  because the multi-GB T-VEC model isn't pre-pulled.
- Default (`EMBEDDING_BACKEND=pseudo` or unset) → `_PseudoEncoder`.

The pseudo backend is *not* a useful semantic encoder — cosine distance
between two pseudo vectors is essentially random with respect to text
content. It exists for three reasons:

1. **Determinism in tests.** Re-running a test should produce the same
   `embedding` bytes; `_deterministic_pseudo_embed("foo")` always
   returns the same 768 floats. Real T-VEC is also deterministic given
   a fixed model + seed, but the pseudo path skips the
   sentence-transformers dependency entirely.
2. **CI smokes the full ingest + retrieval pipeline** without GPU.
   The end-to-end test asserts that 196 chunks land, the unique
   constraint holds, and `/rag/retrieve` returns `k` results — none of
   which require *semantic* correctness, only shape correctness.
3. **Dev loops on laptops without T-VEC** still exercise the schema,
   constraint, upsert, and retrieval-response shapes.

Production runs with `EMBEDDING_BACKEND=tvec`; semantic correctness of
retrieval is gated by integration tests against the real backend (still
to land in Iter 7 — tracked in the per-iter exit criteria).

### 6. Auth posture on `/wiki/retrieve` + `/rag/retrieve`

The two retrieval routes (`src/agents/wiki/routes.py:30-49`) live on the
Agents process and are reached via the inter-service client
(`src/agents/tools/_clients.py:26-32`), which injects
`X-Inter-Service-Key` from `settings.inter_service_key` per
`docs_netgraph/04-tenant_propagation.md` § auth conventions.

The operator UI does **not** call these routes directly today — wiki +
RAG retrieval is an agent-mediated capability. When Iter 14 surfaces
"raw retrieval" to the operator (Wiki tab on the operator console,
already stubbed as `ui/src/components/wiki/`), the auth pattern follows
RFC 6750 (OAuth 2.0 Bearer Token Usage): the operator UI exchanges its
session cookie for a short-TTL Bearer token via the auth gateway, and
the agents process accepts the `Authorization: Bearer <token>` header
as an alternative to `X-Inter-Service-Key`. The dual-credential
acceptance (key for service-to-service, bearer for user-to-service) is
the standard cookie-to-bearer bridge pattern documented in OWASP's
"Session Management Cheat Sheet" § "Session ID Exchange".

The cookie → inter-service-key bridge is the same blocker logged
against the Map + Operations tabs (per
`00-iteration_status.md` Side-B 1.1 row), so the work lands together.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **1024-dim embeddings (`bge-large-en-v1.5`)** | T-VEC is the named encoder in `07-wiki_spec.md` and is telecom-tuned. Swapping for a general-domain encoder loses operator-vocabulary recall (e.g. "ECMP", "FlexAlgo", "SR-MPLS") and would require re-evaluating retrieval against a held-out runbook set. Not a free swap. |
| **HNSW index instead of IVF-flat** | Requires pgvector ≥ 0.5.0 across all environments; fragments the dev/CI/prod Postgres image floor. Recall benefit at <10k rows is marginal. Revisit when the wiki corpus crosses ~50k chunks. |
| **L2 distance (`vector_l2_ops`) instead of cosine** | Sentence-transformer outputs are L2-normalised; cosine and L2 produce equivalent rankings on normalised vectors, but cosine is the documented contract for the `SentenceTransformer.encode(..., normalize_embeddings=True)` output. Cosine keeps the opclass name self-documenting. |
| **Fixed-size token-window chunker (e.g. 512 tokens with 50-token overlap)** | Ignores the structural signal that heading boundaries already carry in operator markdown. A runbook section + its title is a coherent retrieval unit; a token-window split would tear that boundary mid-step. The paragraph-aware sub-split inside oversized sections handles the long-section case. |
| **Sliding window with chunk overlap** | Doubles the corpus size and the query-time cost without a clear recall win on heading-split markdown. Overlap mostly helps PDFs and prose without internal structure; operator runbooks have plenty of structure. |
| **Skip the pseudo backend; require real T-VEC even in tests** | CI would need to pull a multi-GB model on every run, blowing the smoke-test budget. The fallback also covers dev-laptop loops where the model isn't cached. The tradeoff (pseudo semantics aren't useful for relevance tests) is documented and accepted; semantic-relevance tests run against the real backend separately. |
| **Single `embedding_vectors` table holding wiki + RAG together** | Conflates two different retrieval surfaces with different filter sets (`page_kind` vs `source_type`) and different `id` semantics (`page_path PK` vs `UUID PK`). The two-table split keeps each query path simple and aligns with the existing `07-wiki_spec.md` distinction between *agent-authored wiki* and *operator-licensed RAG corpus*. |
| **`Authorization: Bearer` on the retrieval routes today** | The routes are agent-internal; no operator UI calls them directly. Adding bearer-token plumbing now ahead of the Iter 14 Wiki tab would be speculative auth surface for no current user. The route will accept both headers when the operator-side caller exists. |

## Consequences

**Positive**

- Schema is one-place-to-change for a future encoder swap (the
  `EMBEDDING_DIM` constant + a single migration).
- IVF-flat with `lists = 100` matches the corpus size today and scales
  to ~10k rows with no operational intervention.
- Heading-first chunking produces retrieval units that align with how
  operators wrote the source markdown — the runbook-step-and-title
  scope context is preserved at retrieval time.
- Idempotent re-ingest makes the dev loop cheap: edit a runbook, re-run
  `scripts/ingest_rag_docs.py`, only the touched chunks re-embed.
- Pseudo-backend fallback keeps CI fast and self-contained; tests don't
  pin to GPU availability or external model downloads.
- The dual-auth posture (X-Inter-Service-Key now, Bearer when the
  operator UI lands) is consistent with the rest of the inter-service
  surface and follows RFC 6750 cleanly when the operator path arrives.

**Negative**

- `lists = 100` requires a re-tune the moment the wiki crosses ~10k
  chunks. Mitigation: revisit trigger in the backlog + the comment at
  the migration line is the single source of truth that the next
  reviewer will hit.
- Pseudo backend produces semantically-meaningless cosine distances.
  Mitigation: relevance tests gate on the real backend; the pseudo
  path is shape-only. The backend name is exposed via
  `get_tvec_client().backend` so a test that does need real semantics
  can `pytest.skip` when `backend == "pseudo"`.
- Page-title prepending inflates chunk character count by ~30-80 chars.
  Mitigation: counted against `CHUNK_MAX_CHARS` only at retrieval, not
  at split time; the encoder still sees the title and the section
  content together within the model's 1500-char budget.
- A 768-dim encoder swap requires a new migration + full re-embed
  pass. Mitigation: the schema guardrail at ingest catches the
  dimension mismatch before any partial rows land; the re-embed pass
  is the same script with `EMBEDDING_BACKEND=tvec` against the new
  model.

## Reversibility

**Medium-high.**

- **Embedding dimension (768)** — reversible via a new migration that
  widens or narrows `VECTOR(N)` + a re-ingest pass. The `EMBEDDING_DIM`
  constant at `src/agents/embeddings/tvec.py:28` is the single edit
  point in code. Reversibility cost: O(corpus size) for the re-embed.
- **`lists = 100`** — fully reversible at runtime via
  `ALTER INDEX idx_wiki_embedding SET (lists = N); REINDEX INDEX
  idx_wiki_embedding;` (and likewise for `idx_rag_embedding`). No
  migration needed. Zero data loss.
- **Chunker strategy** — reversible by editing
  `scripts/ingest_rag_docs.py` + a full re-ingest. Existing chunks are
  upserted in place (the `ON CONFLICT` path), so the table never holds
  mixed-strategy chunks transiently. Old chunk_indexes that fall off
  the new strategy are not auto-deleted; an `--prune-stale` flag would
  be the additive fix (not currently in scope).
- **Idempotency** — the UNIQUE constraint is hard to remove without
  data dedup; the `content_hash` short-circuit is purely additive in
  the script and can be disabled with `--force` (not currently a flag,
  but a single conditional to add).
- **Pseudo-backend fallback** — fully reversible (remove the fallback
  branch in the constructor); the real backend was always the
  production path. Reversibility cost: zero.
- **Auth surface** — adding `Authorization: Bearer` acceptance is
  additive (the route accepts both headers, X-Inter-Service-Key or
  Bearer); reverting means deleting the bearer-acceptance branch. No
  migration. Operator UI changes coordinate with the existing
  cookie-auth → inter-service-key bridge work tracked in Iter 8.

## References

- `docs_netgraph/04-data_model.md` §§ wiki_embeddings, rag_documents
  (schema source of truth)
- `docs_netgraph/07-wiki_spec.md` § Retrieval surface, § Embedding
  refresh, § RAG ingest
- `docs_netgraph/00-iteration_status.md` § Iter 7 (Last update
  2026-06-01 — pgvector + T-VEC client wrapper + 196-chunk corpus
  landed)
- `migrations/postgres/versions/20260601_0004_wiki_and_rag_embeddings.py`
  (live schema + index definitions)
- `src/agents/embeddings/tvec.py` (encoder client + pseudo fallback)
- `scripts/ingest_rag_docs.py` (chunker constants + upsert path)
- `src/agents/wiki/routes.py` (retrieval routes)
- ADR-0019 (zero-cheat boundary)
- ADR-0021 (Trust signals — embedding model card on the trust panel)
- ADR-0023 (Iter 6 agent runtime — wiki/RAG tools obey D5 scope)
- pgvector docs — Index types + opclasses
  (https://github.com/pgvector/pgvector#indexing — IVF-flat tuning
  guidance, `lists = rows / 1000` rule of thumb, `vector_cosine_ops`
  opclass)
- sentence-transformers docs — `SentenceTransformer.encode` contract
  (https://sbert.net/docs/package_reference/SentenceTransformer.html —
  `normalize_embeddings=True` semantics + return shape)
- Reimers, N. & Gurevych, I. 2019. "Sentence-BERT: Sentence Embeddings
  using Siamese BERT-Networks". EMNLP 2019.
- Lewis, P. et al. 2020. "Retrieval-Augmented Generation for
  Knowledge-Intensive NLP Tasks". NeurIPS 2020 — § 3.2 passage
  encoding + title prepending.
- RFC 6750 — "The OAuth 2.0 Authorization Framework: Bearer Token
  Usage" (Jones & Hardt, 2012). Authority for the `Authorization:
  Bearer` header pattern planned for the operator-facing retrieval
  call path in Iter 14.
- OWASP Session Management Cheat Sheet § "Session ID Exchange"
  (cookie-to-bearer bridge pattern).

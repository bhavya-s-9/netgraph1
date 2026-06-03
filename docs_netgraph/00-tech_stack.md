# Tech Stack

Every library and tool used, with rationale.

---

## Languages

| Language | Use | Version |
|---|---|---|
| **Python** | All backend processes | 3.11+ |
| **TypeScript** | UI | 5.x |
| **SQL** | Postgres schema + queries | PostgreSQL 16 dialect |
| **Cypher** | Neo4j queries | Neo4j 5.x dialect |
| **YAML** | Config, vendor templates, safety constraints | — |
| **Markdown** | Wiki, docs | CommonMark |

---

## Backend (Python)

### Core framework

| Library | Purpose | Why |
|---|---|---|
| **FastAPI** | HTTP API framework | Async, schema-first via Pydantic, ASGI |
| **Uvicorn** | ASGI server | Native FastAPI server |
| **Pydantic** | Schema validation, settings | Type-driven, runtime validation |
| **httpx** | HTTP client (async) | Modern async client with retries |
| **WebSockets** | Live event streams | Native FastAPI WebSocket support |

### LLM and embeddings

| Library | Purpose | Why | Pinned identifier |
|---|---|---|---|
| **LiteLLM** | LLM proxy | Single interface across providers; handles GPT-OSS tool-call quirks | `litellm>=1.50.0` |
| **GPT-OSS-120b** | LLM | Sole reasoning LLM, unlimited usage | LiteLLM model name: `gpt-oss-120b` (configured per operator's deployment) |
| **sentence-transformers** | Embedding inference | Loads T-VEC from HuggingFace | `sentence-transformers>=3.0.0` |
| **T-VEC** | Telecom-tuned embedding model | NetoAI's open-sourced model, telecom acronyms tokenise well | **HuggingFace path: `NetoAI/T-VEC`** (see below) |

#### T-VEC model resolution

The T-VEC embedding model is loaded from HuggingFace at first run. Configuration:

```python
# src/common/embeddings.py
from sentence_transformers import SentenceTransformer

EMBEDDING_MODEL_ID = os.getenv("EMBEDDING_MODEL_ID", "NetoAI/T-VEC")
EMBEDDING_DIM = 768   # T-VEC produces 768-dim vectors
EMBEDDING_FALLBACK = "sentence-transformers/all-mpnet-base-v2"   # 768-dim general-purpose fallback

def load_embedder():
    try:
        return SentenceTransformer(EMBEDDING_MODEL_ID)
    except Exception as e:
        log.warning(f"T-VEC unavailable ({e}); falling back to {EMBEDDING_FALLBACK}")
        return SentenceTransformer(EMBEDDING_FALLBACK)
```

Env var `EMBEDDING_MODEL_ID` allows override. Default canonical path is `NetoAI/T-VEC`. If the operator deploys a different telecom-tuned model (some operators may fine-tune their own), they set the env var.

`pgvector` schema fixed at 768 dimensions. If a different model with different dimensionality is used, the migration must be updated (see ADR before changing).

Fallback model `sentence-transformers/all-mpnet-base-v2`:
- Same 768 dimensions
- General-purpose; weaker on telecom acronyms (AMF, UPF, NRF, ISIS, BGP, MPLS)
- Acceptable for dev work; not recommended for production

#### LiteLLM config

`config/litellm.yaml`:

```yaml
model_list:
  - model_name: gpt-oss-120b
    litellm_params:
      model: openai/gpt-oss-120b
      api_base: ${LITELLM_BASE_URL}
      api_key: ${LITELLM_API_KEY}
      temperature: 0.0          # deterministic outputs for replay
      max_tokens: 4096

general_settings:
  fallbacks:
    - { gpt-oss-120b: ["gpt-oss-120b-fallback"] }
  request_timeout: 30
  num_retries: 2
```

Start LiteLLM proxy alongside `start.py` if it's not already running:

```bash
litellm --config config/litellm.yaml --port 4000
```

Or rely on operator's pre-existing LiteLLM gateway by setting `LITELLM_BASE_URL` to the gateway URL.

### Graph and reasoning

| Library | Purpose | Why |
|---|---|---|
| **LangGraph** | Agent state machines | Tool loop, conditional routing, checkpointing |
| **NetworkX** | In-process graph algorithms | Dijkstra, paths, blast radius computed locally |
| **Neo4j Python driver** | Twin KG access | Official driver |
| **pyshacl** *(optional)* | SHACL evaluation | If full SHACL adopted; otherwise YAML DSL is built in-house |

### Databases

| Library | Purpose | Why |
|---|---|---|
| **psycopg[binary]** | Postgres client | Modern async-capable |
| **SQLAlchemy** | Query builder + ORM | Dialect-agnostic queries |
| **alembic** | Postgres migrations | Schema versioning |
| **pgvector** | Vector storage | Postgres extension, native indexing |
| **neo4j (driver)** | Graph store | Official Python driver |
| **sqlite3** (stdlib) | Audit log | Built-in, single-file, append-only |

### Observability

| Library | Purpose | Why |
|---|---|---|
| **loguru** | Structured logging | JSON output, rotation, no boilerplate |
| **prometheus-client** | Metrics | Standard Prometheus exporter |

### Telemetry simulation

| Library | Purpose | Why |
|---|---|---|
| **pysnmp** | SNMP trap emission | Real SNMP wire format |
| **pygnmi** | gNMI server | OpenConfig-compatible streaming |
| **Loguru / Python logging** | Syslog emission | RFC 5424 / RFC 3164 formats |

### Testing

| Library | Purpose | Why |
|---|---|---|
| **pytest** | Test runner | Standard |
| **pytest-asyncio** | Async test support | For FastAPI + httpx |
| **pytest-cov** | Coverage | CI reporting |
| **hypothesis** | Property-based testing | For protocol parsers + invariants |
| **testcontainers** | Ephemeral Postgres/Neo4j in CI | Real integration tests |

### Quality

| Library | Purpose | Why |
|---|---|---|
| **ruff** | Linter + formatter | Fast, replaces flake8/black/isort |
| **mypy** | Type checker | Strict mode |
| **pre-commit** | Pre-commit hooks | Local enforcement |

### Utilities

| Library | Purpose | Why |
|---|---|---|
| **tenacity** | Retry decorator | Exponential backoff, jitter |
| **circuitbreaker** | Circuit breaker pattern | Protects against cascading LLM failures |
| **python-dotenv** | Load `.env` files | Standard |
| **typer** | CLI scaffolding | For scripts and management commands |
| **rich** | Terminal output | Pretty logs in dev |

---

## Frontend (TypeScript / React)

### Core framework

| Library | Purpose | Why |
|---|---|---|
| **React** | UI framework | Largest ecosystem for ops dashboards |
| **Vite** | Dev server + bundler | Fast HMR, minimal config |
| **TypeScript** | Type safety | Catches bugs early |

### Routing and state

| Library | Purpose | Why |
|---|---|---|
| **React Router** | SPA routing | Standard |
| **TanStack Query** | Server-state cache | Handles refetch, polling, mutations |
| **Zustand** | Local UI state | Lighter than Redux, sufficient |

### Visualisation

| Library | Purpose | Why |
|---|---|---|
| **Cytoscape.js** | Topology graph rendering | Production-grade network visualisation |
| **D3.js** | Charts (slopes, trends, distributions) | Standard for data viz |
| **Recharts** *(alternative)* | Simpler charts | If D3 overhead unjustified |
| **react-flow** *(alternative)* | Node-edge diagrams | For agent flow visualisation |

### Components

| Library | Purpose | Why |
|---|---|---|
| **shadcn/ui** | Component primitives | Headless, themeable, copy-paste-able |
| **lucide-react** | Icon set | Consistent, dark-theme friendly |
| **Tailwind CSS** | Utility CSS | Fast styling, dark-theme via class |

### Real-time

| Library | Purpose | Why |
|---|---|---|
| **Native WebSocket API** | Live updates | Browser-built-in |
| **reconnecting-websocket** | Auto-reconnect | Resilient to drops |

### Testing

| Library | Purpose | Why |
|---|---|---|
| **Vitest** | Test runner | Native Vite integration |
| **React Testing Library** | Component tests | Standard |
| **Playwright** *(later)* | E2E browser tests | When v1 stabilises |

---

## Data stores

| Store | Version | Purpose |
|---|---|---|
| **Postgres** | 16 | Relational + pgvector |
| **pgvector** | 0.6+ | Vector storage extension |
| **Neo4j Community** | 5.x | Graph KG |
| **SQLite** | 3.x (bundled with Python) | Audit log |

---

## Local dev tooling

| Tool | Purpose |
|---|---|
| **Python venv or uv** | Virtualenv |
| **Node.js 20+** | UI dev |
| **npm or pnpm** | UI package manager |
| **git** | Version control |
| **Docker** *(optional)* | Postgres + Neo4j convenience (not for app containers) |
| **VS Code** | Recommended editor with Python + Pylance + Tailwind extensions |

---

## CI / CD

| Tool | Purpose |
|---|---|
| **pre-commit** | Local hooks: ruff + mypy + fast pytest |
| **GitHub Actions** *(when dev #2 joins)* | PR validation |

No Docker images for the app. No Helm. No GitOps.

---

## Excluded

Explicitly chosen NOT to use:

| Tool | Rejection reason |
|---|---|
| **OpenTelemetry** | Without a viewer (Jaeger/Tempo), traces are unused |
| **Grafana** | Operator UI Health tab covers our needs |
| **Kubernetes** | No deployment target |
| **Helm** | No K8s |
| **gRPC** | HTTP+WebSockets sufficient at our scale |
| **Redis** | In-memory caching not needed at single-process scale |
| **Kafka / RabbitMQ** | Direct HTTP between services sufficient |
| **Keycloak** | No OIDC needed for single-user |
| **HashiCorp Vault** | `.env` is fine for sandbox |
| **Datadog / New Relic** | Free Prometheus covers our needs |
| **Sentry** | Loguru + audit chain covers errors |
| **Streamlit** | Not flexible enough for operator UI |
| **gRPC-Web** | No gRPC backends |
| **TSLAM-4B local** | Too slow on a laptop CPU |

---

## Dependency pinning

All Python dependencies pinned in `pyproject.toml` + lockfile (uv.lock or poetry.lock).
All Node dependencies pinned in `package.json` + lockfile (`pnpm-lock.yaml` or `package-lock.json`).

Lockfiles committed. Reproducible builds.

---

## Upgrade policy

- **Patch releases**: auto-upgrade in CI
- **Minor releases**: manual upgrade, ADR if behaviour changes
- **Major releases**: ADR + migration plan + integration tests pass

---

## License audit

All dependencies must be one of: MIT, Apache 2.0, BSD-3-Clause, ISC, Mozilla Public License.

Check on every dependency add via `pip-licenses` or equivalent.

GPL/AGPL dependencies require explicit ADR and legal note.

---

## External APIs and accounts needed

| Service | Use | Account required |
|---|---|---|
| GPT-OSS-120b via LiteLLM | LLM inference | Yes — user provides credentials |
| HuggingFace | T-VEC model download | Free account |
| (none others) | — | — |

No paid services. No cloud accounts beyond what the user already has.

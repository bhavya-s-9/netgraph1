# Setup Guide

How to install, configure, and run Netgraph.

---

## Prerequisites

### Operating system

- Windows 11 (primary target)
- macOS 13+ (works, untested)
- Linux (any modern distro, untested)

### Hardware

- 16 GB RAM minimum (8 GB usable for the app stack)
- 4-core CPU minimum
- 10 GB free disk

### Software

| Tool | Required version | Where to get |
|---|---|---|
| Python | 3.11 or 3.12 | python.org or pyenv |
| Node.js | 20 LTS | nodejs.org |
| Git | any modern | git-scm.com |
| Postgres | 16 | postgresql.org/download |
| Neo4j Community | 5.x | neo4j.com/download |

Postgres requires `pgvector` extension. Install via:
```
psql -d netgraph -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

---

## Step 1 — Clone the repo

```
git clone <repo-url> netgraph
cd netgraph
```

---

## Step 2 — Python environment

Using `uv` (recommended, fast):

```
uv sync
uv venv
.venv\Scripts\activate           # Windows
source .venv/bin/activate         # macOS/Linux
```

Using `poetry`:

```
poetry install
poetry shell
```

---

## Step 3 — Install pre-commit hooks

```
pre-commit install
```

This ensures every commit is linted, type-checked, and quick-tested.

---

## Step 4 — Configure environment

Copy the template:

```
copy .env.example .env             # Windows
cp .env.example .env               # macOS/Linux
```

Edit `.env`:

```bash
# LLM
LITELLM_BASE_URL=https://your-litellm-endpoint
LITELLM_API_KEY=your-key
LLM_MODEL=gpt-oss-120b

# Postgres
POSTGRES_DSN=postgresql://netgraph:netgraph@localhost:5432/netgraph

# Neo4j
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your-password
NEO4J_DATABASE=netgraph

# Inter-service auth
INTER_SERVICE_KEY=local-dev-shared-key

# Operator auth (per ADR-0015)
# v1 uses local credentials in data/operators.json (argon2id hashed).
# Set AUTH_PROVIDER=oidc and fill OIDC_* to swap to OIDC in production.
AUTH_PROVIDER=local
OIDC_ISSUER=
OIDC_CLIENT_ID=
OIDC_CLIENT_SECRET=

# Verdict Oracle private channel (per 05-verdict_oracle.md)
JUDGE_KEY=local-dev-judge-key
JUDGE_PORT=8106

# Port shifts (per ADR-0016)
PORT_AGENTS=8105
PORT_VERDICT=8106

# UI dev server ports
PORT_UI_OPERATOR=3030
PORT_UI_SIM=3001

# Sim
SIM_SEED=1337
SIM_PROFILE=standard

# Observability
LOG_LEVEL=INFO
LOG_FORMAT=json

# Optional
REGION=EU
TENANT_NAME=default
```

---

## Step 5 — Postgres setup

```
psql -U postgres
CREATE USER netgraph WITH PASSWORD 'netgraph';
CREATE DATABASE netgraph OWNER netgraph;
\c netgraph
CREATE EXTENSION IF NOT EXISTS vector;
\q
```

Run migrations:

```
python scripts/apply_migrations.py
```

This applies all Alembic migrations and Neo4j constraints.

---

## Step 6 — Neo4j setup

Start the Neo4j desktop or service. Create a database named `netgraph` (you said you'll do this manually).

Default credentials: `neo4j` / your-password (set during Neo4j install). Match these in `.env`.

Verify connectivity:

```
python -c "from neo4j import GraphDatabase; d = GraphDatabase.driver('bolt://localhost:7687', auth=('neo4j', 'your-password')); d.verify_connectivity()"
```

---

## Step 7 — Build the UI

```
cd ui
npm install
npm run build
cd ..
```

For dev mode, you don't need to build — Vite serves directly.

---

## Step 8 — Run everything

```
python start.py
```

This launches seven processes in separate terminal windows:

1. Simulator on :8001
2. Ingest on :8002
3. Twin on :8003
4. NAPI on :8004
5. Agents on :8105 (shifted +100 from canonical 8005 per ADR-0016)
6. Sim Console on :3001
7. Operator Console on :3030

Wait ~10-20 seconds for all processes to boot and become healthy.

Open `http://localhost:3030` for the **Operator Console** (NOC operator's view).
Open `http://localhost:3001` for the **Sim Console** (where you inject faults).

Demo tip: put them side-by-side on two monitors. Inject on the left (sim, amber chrome), watch the operator side respond on the right (blue chrome).

---

## Step 9 — Verify

Open the Operator Console and click through the tabs:

- Operations: empty (no faults active yet)
- Map: 3000 devices, all green
- Agents: seven agents (six ViNG + Wiki Maintainer) all in idle state (●)
- Health strip: all seven dots green (Sim, Ingest, Twin, NAPI, Agents, Verdict Oracle, UI)

Open the Sim Console and verify:

- Topology tab: 3000 devices rendered, all healthy
- Fault Injection tab: catalogue loads with ~50 fault types
- Telemetry tab: live syslog/SNMP/gNMI tails are streaming baseline drift

If anything is red, check `debugging_guide.md`.

---

## Step 10 — Inject a test fault

From the **Sim Console** (Fault Injection tab → pick `fiber_cut`, target `FRA-P-01`, interface `HundredGigE 1/1/c1`, click Inject), or via API:

```
curl -X POST http://localhost:8001/sim/faults/inject \
  -H "Content-Type: application/json" \
  -d '{"fault_id": "fiber_cut", "target_hostname": "FRA-P-01", "target_interface": "HundredGigE 1/1/c1"}'
```

Then switch to the **Operator Console** and watch:
- Operations tab: a Situation appears within seconds
- Map tab: the affected device turns red
- Diagnostics tab: open the Situation, watch evidence chain build
- After ~30-60 seconds: plan appears, awaits operator approval
- Approve via UI → NAPI executes → device returns to green

The operator never sees what was injected — only the symptoms reaching ingest. That is the zero-cheat boundary in action.

---

## Configuration reference

Full list of environment variables in `.env.example`. Common adjustments:

| Variable | Default | Purpose |
|---|---|---|
| `SIM_SEED` | 1337 | Topology randomness seed |
| `SIM_PROFILE` | standard | lite / standard / full — affects device counts |
| `LLM_MAX_TOOL_ROUNDS` | 8 | Cap on agent tool loop iterations |
| `INGEST_DEDUP_WINDOW_SEC` | 60 | Dedup time window |
| `TWIN_RECONVERGE_SLA_SEC` | 60 | NAPI confirmation timeout |
| `WIKI_PROMOTION_ENABLED` | true | Disable to stop wiki updates |
| `LOG_LEVEL` | INFO | DEBUG / INFO / WARNING / ERROR |

---

## Updating

```
git pull
uv sync                              # or poetry install
python scripts/apply_migrations.py
cd ui && npm install && cd ..
```

Restart the stack:

```
python start.py
```

`start.py` first stops anything running on the relevant ports before launching.

---

## Stopping

In each terminal: `Ctrl+C`. Or close all windows.

If processes don't stop cleanly:

```
# Windows
taskkill /F /IM python.exe
taskkill /F /IM node.exe

# macOS/Linux
pkill -f "src.sim.main"
pkill -f "src.ingest.main"
pkill -f "src.twin.main"
pkill -f "src.napi.main"
pkill -f "src.agents.main"
pkill -f "vite"
```

---

## Reset to clean state

To clear all sim state, ingest, twin:

```
curl -X POST http://localhost:8001/sim/reset
curl -X POST http://localhost:8002/ingest/reset
```

To re-load twin from sim:

```
python scripts/load_twin.py --purge
```

To clear the audit log (**DESTRUCTIVE — developer-only convenience; NEVER do this in production**, per NF5.5 indefinite-retention requirement in [00-project_requirements.md](00-project_requirements.md)):

```
rm data/audit.db
python scripts/apply_migrations.py
```

To reset the wiki:

```
rm -rf wiki/situations/* wiki/patterns/*
# Edit wiki/index.md and wiki/log.md manually
```

---

## Disk usage growth

Things that grow over time:

- `data/audit.db` — never deleted, grows ~1 MB per 10000 events
- `wiki/` — grows with promoted cases (slow)
- `logs/*.log` — log rotation configured to 100 MB total per process
- Postgres telemetry partitions — auto-dropped after 30 days

---

## Common issues

See `debugging_guide.md`.

---

## Next steps

- Read `architecture_overview.md` to understand the system
- Read `implementation_plan.md` to see what's built and what's planned
- Read `api_reference.md` to use the APIs directly
- Read `decisions_log.md` to understand why things are designed this way

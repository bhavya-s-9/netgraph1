# NetGraph

Operator-grade autonomous network operations platform. Mirrors the NetoAI product surface (NAPI + DigiTwin + ViNG agents + G-SPEC safety + audit) at simulator scale. Runs on a single laptop.

See `context.md` for the short orientation. `docs_netgraph/` holds full architecture, design, requirements, ADRs.

## Quick start

```
uv sync
cp .env.example .env
# edit .env
python scripts/apply_migrations.py
python start.py
```

Open http://localhost:3000.

## Layout

| Path | Purpose |
|---|---|
| `src/sim/` | Simulator (port 8001) |
| `src/ingest/` | Telemetry ingest + correlation (port 8002) |
| `src/twin/` | Neo4j digital twin (port 8003) |
| `src/napi/` | Network Action API (port 8004) |
| `src/agents/` | Reasoning agents + audit (port 8005) |
| `ui/` | React operator console (port 3000) |
| `docs_netgraph/` | Design and architecture documents |
| `migrations/` | Postgres (alembic) + Neo4j schema |
| `data/` | Generated topology, audit DB, snapshots |
| `wiki/` | LLM-maintained markdown knowledge base |
| `prompts/` | Versioned agent prompts |
| `tests/` | Unit, integration, e2e |

## Iteration status

Live state: `docs_netgraph/00-iteration_status.md`. History: `docs_netgraph/00-changelog.md`. Plan: `docs_netgraph/00-implementation_plan.md`.

Current: Iter 1–3 complete. Iter 5 partial (NAPI runtime landed, 35 tests passing). Iter 4, 6, 7 unblocked or partial. NetoAI-parity track (Iter 10–14) opening for SR/FlexAlgo + chat-pane UI.

## Zero-cheat boundary

Sim alone holds fault truth. Agents must never reach it. Per ADR-0019 + `docs_netgraph/01-simulation_logic.md`. Guards: `tests/sim/test_zero_cheat.py` + `tests/sim/test_internal_truth.py`.

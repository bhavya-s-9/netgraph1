# Netgraph v2 — EP-team brain

Internal Orange Business tool for Evolution Platform team. Three jobs:

1. **Pre-Sales feasibility** — "Can I sell this?" Plain-English customer ask → feasible/infeasible verdict with reasoning and constraint relaxations.
2. **What-If + Planning** — "If I do X, what happens?" + "What should we upgrade?" Sellable bandwidth, impact analysis, upgrade roadmaps.
3. **Post-Sales mitigation** — "Something I sold broke." Splunk-fed alarms → ranked reroute proposals → HITL approval → executed via Cisco NSO / vManage.

## Architecture principles

- **LLM reasons, solver computes.** LLM picks tools; solver (OR-Tools CP-SAT + NetworkX + protocol sim) owns every number. Response validator rejects any number not from a tool result.
- **Adapter-only intake.** Read-only consumer of existing systems (Splunk, ServiceNow, NSO, vManage). Never asks another team to change anything.
- **Sim plays the real world.** v2 runs on a single laptop; v3 swap is URL change.
- **Parallel-mode execution.** NAPI-Write uses the same APIs human engineers use through Cisco NSO / vManage. Not above, not below — peer.
- **Provability everywhere.** Every solver call carries a proof object. Every action enters an audit chain. Replayable from input + tool calls.

## Status

v2 in design + early implementation. See `docs_netgraph/`:
- `00-architecture_ep_centric.md` — full architecture
- `00-implementation_plan_ep_centric.md` — six-phase build plan
- `00-iteration_status.md` — coordination log

v1 archive at `Ng-v1/` (read-only reference).

## Tech

Python 3.11 · FastAPI · Neo4j · Postgres + pgvector · Google OR-Tools · NetworkX · LiteLLM · React + Vite + Cytoscape.js.

## Phase 0 quickstart

```bash
# Install (requires Python 3.11+):
pip install -e ".[dev]"

# Generate the v2 synthesized world:
python -m src.sim.bootstrap

# Run the test suite:
pytest -q
```

The bootstrap script writes `data/manifest/{topology,customers,services,summary}.json`.

## Project layout

```
src/
  sim/
    topology/      # site catalogue + builder + roles + ip plan + interfaces
    bss/           # customer + service generator
    telemetry/     # counters + historical synthesis
    vendors/       # (Phase 4) NAPI-Write CLI templates per vendor
    bootstrap.py   # Phase 0 entry point
    splunk_emitter.py
  twin/
    store/         # catalog, bundles, jurisdictions, maintenance, workspaces
    sla/           # credit math engine
    quotes/        # PDF/HTML generator + currency conversion
    routes/        # (Phase 1+) HTTP endpoints
  agents/          # (Phase 3) tool-loop reasoners
  napi/
    read/          # (Phase 1) SNMP / NetConf / vendor REST pullers
    write/         # (Phase 4) intent executor
  solver/          # (Phase 2) OR-Tools CP-SAT + graph + protocol sim
  splunk_adapter/  # (Phase 1) Splunk webhook + saved-search poller
data/
  sites_v2.yaml             # 42 sites
  catalog_v2.yaml           # products + carriers
  customers_anchor_v2.yaml  # 50 hand-curated anchors + distribution rules
  service_classes_v2.yaml   # Orange 4-class + 4 overlay
  sla_tariffs_v2.yaml       # tier table + credit weights
  bundles_v2.yaml           # 6 bundles
  jurisdictions_v2.yaml     # 21 jurisdictions (GDPR, sovereign EU, US, APAC, etc.)
  fx_rates.yaml             # static FX snapshot
  maintenance_seed_v2.yaml  # 20 future + past maintenance windows
  splunk_event_templates_v2.yaml  # 40 named templates
  vendor_oids/              # 4 vendors (Cisco IOS-XR/XE, Nokia, Juniper)
  vendor_sr_grammar/        # 3 vendors with SR
tests/
  sim/   twin/  agents/  solver/
Ng-v1/   # archived v1 (read-only reference)
docs_netgraph/
  00-architecture_ep_centric.md
  00-implementation_plan_ep_centric.md
  00-iteration_status.md
  Neto Ai_Demo/             # meeting transcript + screenshots
```
</content>
</invoke>
# NetGraph context

Operator-grade autonomous network ops platform. Mirrors NetoAI surface (NAPI + DigiTwin + ViNG agents + G-SPEC safety + audit) at simulator scale. Single laptop.

## Source of truth

`docs_netgraph/` — design, data, ADRs. Cite specific file when applying a rule.

Key docs:
- `00-iteration_status.md` — current iteration state, blockers, ownership
- `00-implementation_plan.md` — phased plan
- `00-changelog.md` — landed work
- `00-architecture_overview.md` — system map
- `01-network_plan.md` — vendor + protocol references
- `01-simulation_logic.md` — sim contract
- `adr/` — architecture decisions

## Services

| Port | Service | Path |
|---|---|---|
| 8001 | Simulator | `src/sim/` |
| 8002 | Ingest + correlation | `src/ingest/` |
| 8003 | Twin (Neo4j) | `src/twin/` |
| 8004 | NAPI | `src/napi/` |
| 8005 | Agents + audit | `src/agents/` |
| 3000 | Operator UI | `ui/` |

## Zero-cheat boundary (ADR-0019)

Sim alone holds fault truth. Agents must never reach it.

Reject any change that:
- Exposes `fault_id`, `is_faulty`, `active_fault`, `fault_label`, or anything derived from `Device._Device__active_fault` on a new route
- Imports `src.sim.internal_truth`, `src.sim.scenarios.engine`, `src.sim.device_registry`, `_ActiveFault` from `src/agents/`
- References `/sim/internal-truth/*` or `/sim/faults/active` URLs from agents-side config

Guards: `tests/sim/test_zero_cheat.py` + `tests/sim/test_internal_truth.py`.

Fault state goes to operator UI Internal Truth panel, Verdict Oracle (isolated trust band per ADR-0013), audit chain post-closure. Nowhere else.

## Build principles

- Realistic only. Real vendor syslog formats, real SNMP OIDs, real 3GPP 5G semantics, real TMF API shapes.
- No fabricated data. Every detail traces to a reference per `docs_netgraph/01-network_plan.md`.
- User not a networking specialist — explain terms plainly on first use.

## Operating rules

- Update `docs_netgraph/00-iteration_status.md` on every landing before final summary.
- Remove filler words. Short 3-6 word sentences. Run tool, show result, stop.
- Plain language. Default to everyday analogies.

## Quick start

```
uv sync
cp .env.example .env
python scripts/apply_migrations.py
python start.py
```

Open http://localhost:3000.

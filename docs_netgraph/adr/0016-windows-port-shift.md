# ADR-0016 — Shift Agents/Verdict ports off 8005/8006 on Windows

**Status**: Accepted
**Date**: 2026-05-28

---

## Context

`docs_netgraph/03-transport_contracts.md` documents the Agents process on port
8005 and the Verdict Oracle on 8006. On Windows 11 development hosts, port
8005 may be persistently held by the kernel-mode `http.sys` driver due to a
URL ACL reservation (often left behind by Java app servers — Apache Tomcat
defaults to 8005 for its shutdown listener).

Symptom observed during Iteration 0 boot: `netstat -ano` shows
`TCP 0.0.0.0:8005 LISTENING PID 4 (System)` with no userland process holding
it; `start.py` cannot kill kernel-owned ports.

Releasing the reservation requires admin (`netsh http delete urlacl`) or
disabling the responsible service, both of which we don't want to force on
the operator just to boot the scaffold.

## Decision

Shift the canonical ports on this project's local config by +100:

| Service | Doc-canonical | Local | Reason |
|---|---|---|---|
| Agents | 8005 | **8105** | Windows http.sys conflict |
| Verdict Oracle | 8006 | **8106** | Adjacency with Agents |

Sim/Twin/Ingest/NAPI ports unchanged (8001/8003/8002/8004). UI ports: **Operator Console 3030**, **Sim Console 3001** (both Vite dev servers, see [08-design_plan.md](../08-design_plan.md)).

`src/common/config.py` and `.env.example` carry the new defaults; UI client
URLs follow `settings` so this is a one-line change. Operators on non-Windows
hosts can override via `.env` to match the doc defaults.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| `netsh http delete urlacl url=http://+:8005/` | Requires admin; not user-friendly |
| Stop the service holding 8005 | We can't identify generically; varies per host |
| Document workaround only, keep 8005 default | Boot fails on first run for many Windows users |
| Move all six ports | Sim/Twin/Ingest/NAPI/UI work fine; minimal change preferred |

## Consequences

Positive:
- Boot works on stock Windows installs without admin intervention
- One-config change; UI and start.py read from `settings`

Negative:
- Diverges from `docs_netgraph/03-transport_contracts.md` until that doc is
  updated to point at this ADR
- Operators familiar with the docs may type 8005 first

## Reversibility

Easy. Restore `port_agents=8005`, `port_verdict=8006` in `config.py` once the
underlying URL ACL is cleared on the host.

## References

- `docs_netgraph/03-transport_contracts.md` (port assignments)
- `docs_netgraph/00-implementation_plan.md` Iter 0 exit gate
- Microsoft docs: "Reserve a URL with netsh"

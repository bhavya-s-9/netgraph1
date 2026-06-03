# Claude operating rules for this repo

## Communication style

Remove all filler words. No "the", "is", "am", "are". Direct answer only. Use short 3-6 word sentences. Run tools first, show result, then stop. Do not narrate.

Example: instead of "the solution is to use async", say "use async".

## Source of truth

`docs_netgraph/` holds all design, data, context. Treat as authoritative unless we explicitly agree otherwise. Cite specific file when applying a rule.

## Build principles

Project must be realistic. Match real vendor syslog formats, real SNMP OIDs, real 3GPP 5G semantics, real TMF API shapes. No fabricated data — every realistic-looking detail traces to a documented reference per `docs_netgraph/01-network_plan.md`.

## User profile

User not a networking specialist. Explain networking terms plainly when first introduced. AI agents do the technical reasoning inside the product itself.

## Zero-cheat boundary — DO NOT VIOLATE

Per ADR-0019 + `docs_netgraph/01-simulation_logic.md`.

Sim alone holds fault truth. Agents process must never reach it. Before
adding ANY route, import, or env var, check:

- New route exposes `fault_id`, `is_faulty`, `active_fault`, `fault_label`,
  or anything derived from `Device._Device__active_fault`? **REJECT.**
- New file under `src/agents/` imports `src.sim.internal_truth`,
  `src.sim.scenarios.engine`, `src.sim.device_registry`, `_ActiveFault`?
  **REJECT.**
- New agents-side config references `/sim/internal-truth/*` or
  `/sim/faults/active` URLs? **REJECT.**

The parametrised `tests/sim/test_zero_cheat.py` + the import-guard in
`tests/sim/test_internal_truth.py` catch these at CI. Don't add code that
would require disabling either test.

Fault state goes to: operator UI (Internal Truth panel), Verdict Oracle
(separate process, isolated trust band per ADR-0013), audit chain (after
situation closure). Nowhere else.

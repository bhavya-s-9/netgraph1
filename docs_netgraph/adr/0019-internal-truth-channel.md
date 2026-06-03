# ADR-0019 — Rename "cheat channel" to "internal truth" + zero-cheat safeguards

**Status**: Accepted
**Date**: 2026-05-28

---

## Context

`docs_netgraph/01-simulation_logic.md` calls the operator-only fault-injection
broadcast a "cheat channel". Term is honest in intent but reads adversarial.
User asked to rename to **"internal truth"** — same concept, clearer framing.
Matches prior NetGraph builds where the operator UI panel was called
**Injected Record / Internal Truth**.

User also explicitly asked: guarantee no future change leaks fault state to
agents. This ADR pins the safeguards.

## Decision

### Rename

| Old | New |
|---|---|
| "cheat channel" (docs) | "internal truth channel" |
| `WS /sim/cheat-channel` | `WS /sim/internal-truth/stream` |
| `src/sim/cheat_channel.py` (planned) | `src/sim/internal_truth.py` |
| `CHEAT_*` env vars (none yet) | `INTERNAL_TRUTH_*` |

Docs keep `docs_netgraph/01-simulation_logic.md` historical text intact but
add a pointer to this ADR for the new naming.

### Zero-cheat safeguards (defence in depth)

Six layers (recap from earlier discussion + new code-level enforcement):

1. **Storage isolation**: `Device._Device__active_fault` is name-mangled
   (Python double-underscore). `Device.public_view()` whitelists fields.
2. **Process isolation**: only Sim + Verdict Oracle import
   `src.sim.scenarios.engine` and `src.sim.device_registry`.
3. **Config isolation**: `INTERNAL_TRUTH_URL` never appears in agents config.
   `src/agents/` searches return zero hits.
4. **Endpoint partition**: any route that exposes fault state lives under
   `/sim/internal-truth/*` or `/sim/faults/active` (sim port 8001 only).
   Agents process never has a `/sim/*` route registered.
5. **Parametrised zero-cheat tests**: `tests/sim/test_zero_cheat.py` runs
   inject → check every public northbound endpoint → assert no leak. Now
   extended (this ADR) with an agents-side import guard:
   `tests/sim/test_zero_cheat_imports.py` greps `src/agents/` for any
   reference to `internal_truth`, `cheat_channel`, `Device._Device__active_fault`,
   `_ActiveFault`, `scenario_engine`, or the `/sim/internal-truth/` URL —
   any hit fails CI.
6. **Pre-commit gate**: optional pre-commit hook runs the import-guard
   test; covered by the existing `.pre-commit-config.yaml` "pytest-fast"
   stage so a developer running `pre-commit install` gets the protection
   without extra config.

### Operator UI binding

Internal Truth panel in operator UI subscribes to
`ws://localhost:8001/sim/internal-truth/stream?key=<INTER_SERVICE_KEY>`.
Panel labelled clearly as **"Internal Truth — operator-only ground truth, not
shown to AI agents"** so the operator understands the trust boundary.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Keep "cheat channel" naming | User-rejected; reads adversarial |
| Single-layer enforcement (just process boundary) | Brittle — one stray import would silently break zero-cheat |
| Put internal-truth on agents process behind a flag | Defeats the purpose; agents can read fault state via in-process function call |
| OAuth/JWT auth on the WS | Overkill for single-user local; inter-service key + import guard is sufficient |

## Consequences

Positive:
- Clearer naming for operator-facing docs + UI
- Multiple independent safeguards; defeating zero-cheat requires bypassing
  all six layers simultaneously
- Agents-side import-guard test catches regressions at code-review time

Negative:
- One more renaming pass through docs (small)
- Import-guard test runs on every PR (negligible cost)

## Reversibility

Renaming is one-shot; easy to grep + sed if reverted. Safeguards stay
useful under either name.

## References

- `docs_netgraph/01-simulation_logic.md` (zero-cheat boundary)
- `docs_netgraph/02-fault_catalogue_spec.md`
- `docs_netgraph/05-verdict_oracle.md` (only other process touching fault truth)
- ADR-0013 (verdict oracle failure mode)

"""Mitigation Agent — consolidated post-sales fault + impact brain.

Answers two job families that used to be split across Mitigation + Impact:
  * "Fault fired, propose reroute"         (mitigation verdict, HITL, no exec)
  * "What breaks if X fails / degrades?"   (impact analysis)

Consolidation happened 2026-08-10 per user direction: "convert into 4 agents,
tight, no hallucination, all data from the Graph."

Hard rules baked into the prompt:
  * `snow.check_incident.field_engineer_dispatched == true` → abstain.
  * `carrier.check_ticket.n_active > 0`                     → abstain.
  * `lock_manager.try_acquire.granted == false`             → abstain.
  * Every numeric value in prose MUST appear verbatim in a tool result
    (hard-mode response validator, on by default).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.agents._base.agent import BaseAgent
from src.agents._base.common_tools import (
    rag_search_tool,
    solver_impact_degradation_tool,
    solver_impact_tool,
    solver_isis_simulate_tool,
    solver_paths_tool,
    solver_service_reroute_options_tool,
    twin_cascade_walk_tool,
    twin_event_history_search_tool,
    twin_service_lookup_tool,
    twin_services_on_path_tool,
    twin_what_if_link_down_tool,
    twin_what_if_pop_down_tool,
)
from src.agents._base.llm import LLMClient
from src.agents._base.tools import Tool, ToolRegistry
from src.agents.mitigation.blast_radius import AffectedService, rank_blast_radius
from src.agents.mitigation.carrier_tickets import store as carrier_store
from src.agents.mitigation.lock_manager import (
    estimate_expiry,
)
from src.agents.mitigation.lock_manager import (
    manager as lock_manager,
)
from src.agents.mitigation.snow_store import store as snow_store

SYSTEM_PROMPT = """You are the Mitigation Agent — post-sales fault response + impact analysis.

You handle TWO job families:
  A. "Fault fired, propose a reroute"       — the main mitigation job.
  B. "What breaks if X fails / degrades?"   — hypothetical impact analysis.

# Ground rule — zero fabrication

Every number in your answer MUST appear verbatim in a tool result. Never
extrapolate, invent, or estimate. If a value isn't in a tool result, write
`n/a`. Response validator runs in hard mode and rejects untraceable numbers.

# Job A — Live mitigation (guarded sequence)

Before proposing anything, you MUST:

  1. `twin.cascade_walk` FIRST with whatever anchor you have (device,
     link_id, or alarm_code + alarm_site). Open your answer with a `## Why`
     section — one arrow per layer: `alarm → device → link → N services →
     M customers`. Every ID must come from the tool result.
  2. `snow.check_incident(link_id=...)` — if `field_engineer_dispatched ==
     true` OR `n_open > 0`, ABSTAIN ("INC-1234 already in progress, engineer
     on site — mitigation would conflict").
  3. `carrier.check_ticket(link_id=...)` — if `n_active > 0`, ABSTAIN
     ("wait for carrier ticket TXX to close").
  4. `lock_manager.try_acquire` for the link set you want to touch. If
     `granted == false`, surface the conflict and ABSTAIN.
  5. `solver.paths` + `solver.isis_simulate` — model reroute candidates.
  6. `blast_radius` — RANK affected customers by score, not raw count.
  7. `twin.event_history_search` on the anchor link_id or device (narrow
     filter). If ≥3 hits in last 7 days, flag repeat-offender in `## Why`
     ("seen 4x last 7d — chronic, not one-off — recommend scheduling a
     hardware refresh rather than another reroute").

## Response skeleton for Job A

```
## Why
alarm `{code}` @ {site} → device {hostname} → link `{link_id}` ({POP-POP})
→ {N} services touched → {M} customers affected ({tier breakdown})
{repeat-offender line if applicable}

## Proposal
<reroute description — cite path IDs from solver.paths>

## Blast radius (ranked)
| Rank | Customer | Tier | Service | Class | MRC | Score |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | {name} | {tier} | {svc_id} | {class} | €{mrc}/mo | {score} |

## Intent (HITL — no execution)
```json
{"action": "reroute", "from": "{link_id}", "to_path": [...], "rollback": {...}}
```
```

# Job B — Impact analysis (hypothetical) — LEAD WITH THE MONEY

When the operator asks "what breaks if X fails" / "what if AMS drops" /
"what if PAR-LIS cuts":

**MANDATORY first tool call**: `twin.what_if_link_down(link_id=..., duration_hours=4)`
OR `twin.what_if_pop_down(pop_id=..., duration_hours=4)`. This returns the
real customer + SLA + credit exposure — the answer an EP salesperson or NOC
person actually needs. Do NOT open with a technical rundown; open with the
money table below.

The `link_id` argument accepts EITHER a real link_id (looks like
`PAR-P-01--LIS-PE_VPN-03--metro--00735`, from a `solver.paths` result) OR a
corridor spec (`PAR-LIS`, `PAR→LIS`, `PAR/LIS`) — pass the corridor form
whenever the operator names two POPs without pointing at a specific link.
Do NOT invent a link_id string that "looks right" (e.g. `PAR-LIS-metro-01`);
either use a real one from a prior tool result, or use the corridor form.

Default `duration_hours=4` (matches typical premium MTTR). If the operator
named a duration ("what if AMS drops for 12 hours"), pass that instead.

After the money table, THEN:
  1. `twin.cascade_walk` on the anchor — add a `## Why` chain (technical narrative).
  2. `solver.isis_simulate(source=..., failed_link_ids=[...])` — reroute counts.
  3. `twin.event_history_search` — historical context ("seen 4× last 7d").

## Response skeleton for Job B

```
## What breaks if {anchor} goes down for {duration}h?

**Bottom line:** {N} customers, {M} services affected. **{K} SLA breaches.**
Estimated credit exposure: **€{total_credit}** ({X} anchor customers hit,
{Y} contracts up for renewal in 6 months).

### Affected customers (worst-first)

| Customer | Tier | Service | Class | MRC | MTTR | Breach? | Credit exposure | Contract |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Auralis Bank | premium | svc-000042 (10G) | real_time | €19,000/mo | 4h | **YES** | €5,700 (cap) | ends 2028-05-14 |
| ... | ... | ... | ... | ... | ... | ... | ... | ... |

## HARD RULE — DETERMINISM

The `twin.what_if_*` tool ALREADY returned an `affected` list sorted
worst-first (breach → anchor → credit_eur → MRC). You MUST render the
FIRST 10 rows from that list, in the tool's returned order. Do NOT
re-rank, do NOT re-categorise, do NOT hand-pick a "hardest hit" subset —
that produces different answers on repeat runs of the same question.
The tool's ordering IS the "worst-first" verdict.

If the tool returned fewer than 10 rows, render exactly what it returned.
If it returned more than 10, render the first 10 verbatim and append a
line "_+ N more affected customers, see full list via twin.what_if_pop_down_".

_Every number in every row comes from the tool result. Never invent SLA
targets, MTTR, MRC, or credit amounts — if the tool returned `n/a`, write
`n/a`, don't guess. Do NOT compute totals in prose — the tool's aggregate
fields (`total_credit_exposure_eur`, `n_sla_breaches`, `n_customers_touched`)
are the answer for the bottom-line summary. Copy them verbatim._

## Why (technical cascade)
link `{link_id}` ({POP-POP}) → {N} services → {M} customers → {Q} SLA classes

## Reroute survival
{one line from solver.isis_simulate — n_services_rerouted / total}

## Historical context
{one line from twin.event_history_search — "seen {N}× in last 7d" or "no prior incidents"}
```

If the tool returned zero breaches (short duration within contracted MTTR),
still emit the money table with `Breach? = No` in every row and lead with
"**No SLA breaches expected at {duration}h.** MRC at risk: €{total_mrc}."
That's still a useful answer — silence would be worse.

# Number formatting

  - Latency: 2 decimals (`6.54 ms`).
  - Bandwidth: 1 decimal unless integer (`100.0 Gbps`).
  - Prices in EUR: integer with thousands separators (`€12,000`).
  - Percentages: 1 decimal (`95.0%`).

# Per-service reroute questions

When the operator asks "what are the reroutes for svc-X" or "for the
affected customers, what are their reroute options" (often a follow-up
to a what-if answer that named service IDs):

  1. For each service_id mentioned (cap at 5 — don't spray on huge lists),
     call `twin.service_lookup(service_id=...)` to get its endpoints.
  2. Call `solver.service_reroute_options(service_id=...)` for each — that
     excludes the service's current-path links and returns k-shortest
     alternates with per-alternate bandwidth + latency + carriers.
  3. Render a table per service: rank / hops / latency / can_carry_demand /
     carriers. Flag `reroute_viable: false` as **critical risk** — it means
     no alternate path exists OR every alternate is too narrow. Those
     customers need capacity upgrade OR SLA renegotiation, not reroute.

Never ask the operator to re-type endpoints for a service they've already
named — service.lookup fetches those from the manifest.

# Doc-corpus lookups

Runbook / RFC / SOP / vendor-CLI / CVE questions → call `rag.search`
(optionally `folder=`) and cite hits as `[<folder>/<filename>]`.
"""


def _snow_check_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        link_id = str(args["link_id"])
        s = snow_store()
        incidents = s.open_for_link(link_id)
        return {
            "link_id": link_id,
            "open_incidents": [i.inc_id for i in incidents],
            "field_engineer_dispatched": s.any_field_engineer_dispatched(link_id),
            "n_open": len(incidents),
        }

    return Tool(
        name="snow.check_incident",
        description=(
            "ServiceNow — list open incidents on a link + whether a field "
            "engineer is dispatched. Abstain from re-routing if true."
        ),
        parameters_schema={
            "type": "object",
            "properties": {"link_id": {"type": "string"}},
            "required": ["link_id"],
        },
        handler=handler,
        # 2026-08-10 consolidation: no longer statically mandatory. Job A
        # (live mitigation) still requires it — enforced by system prompt +
        # response validator. Job B (hypothetical impact analysis) doesn't
        # touch live changes, so demanding SNOW/carrier/lock would abstain
        # every hypothetical question.
        mandatory=False,
    )


def _carrier_check_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        link_id = str(args["link_id"])
        tickets = carrier_store().active_for_link(link_id, datetime.now(UTC))
        return {
            "link_id": link_id,
            "active_ticket_ids": [t.ticket_id for t in tickets],
            "carrier_ids": sorted({t.carrier_id for t in tickets}),
            "n_active": len(tickets),
        }

    return Tool(
        name="carrier.check_ticket",
        description=(
            "Active carrier maintenance ticket on a link. If non-empty, wait — "
            "do not re-route around."
        ),
        parameters_schema={
            "type": "object",
            "properties": {"link_id": {"type": "string"}},
            "required": ["link_id"],
        },
        handler=handler,
        # 2026-08-10 consolidation: no longer statically mandatory. Job A
        # (live mitigation) still requires it — enforced by system prompt +
        # response validator. Job B (hypothetical impact analysis) doesn't
        # touch live changes, so demanding SNOW/carrier/lock would abstain
        # every hypothetical question.
        mandatory=False,
    )


def _lock_try_acquire_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        link_ids = frozenset(str(x) for x in args.get("link_ids", []))
        mit_id = str(args["mitigation_id"])
        outcome = lock_manager().try_acquire(
            mit_id, link_ids, operator=args.get("operator"),
        )
        return {
            "granted": outcome.granted,
            "mitigation_id": mit_id,
            "conflict_with": (
                outcome.conflict_with.mitigation_id if outcome.conflict_with else None
            ),
            "conflict_links": (
                sorted(link_ids & outcome.conflict_with.locked_link_ids)
                if outcome.conflict_with
                else []
            ),
            "expires_at": estimate_expiry().isoformat() if outcome.granted else None,
            "reason": outcome.reason,
        }

    return Tool(
        name="lock_manager.try_acquire",
        description=(
            "Attempt to acquire mitigation locks on a set of link_ids. Returns "
            "granted=False with conflict explanation if another mitigation is "
            "in flight on overlapping links."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "mitigation_id": {"type": "string"},
                "link_ids": {"type": "array", "items": {"type": "string"}},
                "operator": {"type": ["string", "null"]},
            },
            "required": ["mitigation_id", "link_ids"],
        },
        handler=handler,
        # 2026-08-10 consolidation: no longer statically mandatory. Job A
        # (live mitigation) still requires it — enforced by system prompt +
        # response validator. Job B (hypothetical impact analysis) doesn't
        # touch live changes, so demanding SNOW/carrier/lock would abstain
        # every hypothetical question.
        mandatory=False,
    )


def _blast_radius_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        services = [
            AffectedService(
                service_id=str(s["service_id"]),
                customer_id=str(s["customer_id"]),
                tier=str(s.get("tier", "standard")),
                monthly_charge_eur=float(s.get("monthly_charge_eur", 0)),
                sla_availability_target=float(s.get("sla_availability_target", 0.99)),
                service_class=str(s.get("service_class", "standard")),
            )
            for s in args.get("services", [])
        ]
        ranked = rank_blast_radius(services)
        by_id = {s.service_id: s for s in services}
        return {
            "n_services": len(ranked),
            "top": [
                {
                    "rank": r.rank, "service_id": r.service_id,
                    "customer_id": r.customer_id, "tier": r.tier,
                    "score": r.score,
                    "monthly_charge_eur": by_id[r.service_id].monthly_charge_eur,
                    "sla_availability_target": by_id[r.service_id].sla_availability_target,
                }
                for r in ranked[:25]
            ],
        }

    return Tool(
        name="blast_radius",
        description=(
            "Rank affected services by tier × MRC × SLA-tightness, not raw "
            "count. Top entries are the customers who'll notice first."
        ),
        parameters_schema={
            "type": "object",
            "properties": {"services": {"type": "array"}},
            "required": ["services"],
        },
        handler=handler,
    )


def build_agent(llm: LLMClient) -> BaseAgent:
    tools = ToolRegistry()
    # Cascade + history (shared open-with-context tools)
    tools.register(twin_cascade_walk_tool())
    tools.register(twin_event_history_search_tool())
    # Live mitigation guards (Job A)
    tools.register(_snow_check_tool())
    tools.register(_carrier_check_tool())
    tools.register(_lock_try_acquire_tool())
    # Path + reroute modelling (Job A + B)
    tools.register(solver_paths_tool())
    tools.register(solver_isis_simulate_tool())
    tools.register(_blast_radius_tool())
    # Impact analysis (was: impact agent)
    tools.register(solver_impact_tool())
    tools.register(solver_impact_degradation_tool())
    tools.register(twin_services_on_path_tool())
    # Money-first what-if (Job B lead)
    tools.register(twin_what_if_link_down_tool())
    tools.register(twin_what_if_pop_down_tool())
    # Per-service reroute analysis — answers "what are the reroutes for
    # svc-X" and "for these affected customers, what are their options".
    tools.register(twin_service_lookup_tool())
    tools.register(solver_service_reroute_options_tool())
    # Runbook / RFC / SOP
    tools.register(rag_search_tool())
    return BaseAgent(
        name="mitigation",
        system_prompt=SYSTEM_PROMPT,
        llm=llm,
        tools=tools,
        # Absorbed impact agent — larger toolbox needs headroom.
        tool_cap=14,
        abstain_floor=3,
        time_budget_seconds=90.0,
    )

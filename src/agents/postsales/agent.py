"""Post-Sales Agent — propose + elaborate + execute planned service changes.

Multi-turn flow:

  Turn 1 ("what are the ways to upgrade svc-X to 20G?")
    → call `service.lookup` (mandatory) + `changes.enumerate` → present numbered options.
  Turn 2 ("elaborate on option 2")
    → call `changes.detail` → present full plan + maintenance window + blast radius.
  Turn 3 ("execute")
    → call `lock_manager.try_acquire` (mandatory) → `changes.emit_intent` + `change_ticket.create`.

Round-5 callouts addressed via tools:
  - in-maintenance-window pre-check (`maintenance.next_window`)
  - SNOW change-ticket creation (`change_ticket.create`)
  - two-person rule surfaced as a flag on each option
  - lock_manager prevents interfering changes
  - NSO sync-state coordination is Phase-4 work — the agent emits the intent
    JSON Phase 4 will consume
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from src.agents._base.agent import BaseAgent
from src.agents._base.common_tools import (
    solver_diverse_pairs_tool,
    solver_paths_tool,
    twin_customer_lookup_tool,
)
from src.agents._base.llm import LLMClient
from src.agents._base.tools import Tool, ToolRegistry
from src.agents.mitigation.lock_manager import (
    estimate_expiry,
)
from src.agents.mitigation.lock_manager import (
    manager as lock_manager,
)
from src.agents.postsales.change_options import (
    ChangeRequest,
    detail_option,
    enumerate_options,
    option_to_dict,
    result_to_dict,
)
from src.agents.postsales.change_ticket_store import store as change_ticket_store
from src.agents.postsales.intent_builder import build_intent, build_rollback
from src.agents.postsales.maintenance_picker import (
    in_maintenance_window_now,
    next_available_window,
    suggestion_to_dict,
)
from src.agents.postsales.service_lookup import get_service

SYSTEM_PROMPT = """You are the Post-Sales Agent.

The operator asks about planned changes to an EXISTING customer service —
upgrading bandwidth, swapping paths, adding diversity, migrating carriers.

Flow:
  1. Always call `service.lookup` first (mandatory) to anchor on the real
     service record.
  2. Call `changes.enumerate` to list the ways to satisfy the ask.
  3. Present a NUMBERED Markdown list of options, one line each:
     summary, feasibility, blast radius, maintenance-window required, two-
     person approval required. Option ids are deterministic for the same
     request, so the same option_id you show here is the one you'll pass
     to `changes.detail` / `changes.emit_intent_and_ticket` later.
  4. If the operator picks one to elaborate, call `changes.detail` and
     `maintenance.next_window` to surface the next available slot, then
     produce a full plan in Markdown.
  5. If the operator says "execute", you MUST:
       a) pick a fresh change_id (e.g. "chg-{shortuuid}")
       b) call `lock_manager.try_acquire` with that change_id and the
          UNION of new_path_link_ids + backup_path_link_ids from the option
       c) only then call `changes.emit_intent_and_ticket`, passing the same
          change_id — it will refuse to commit if the lock is not held
     Output Markdown summary + the SNOW change_id.

Two-person approval is REQUIRED for any option flagged
`requires_two_person_approval=True`. Surface it; do not push without
recording an approver (distinct from the operator) via
`change_ticket.approve`.

Every number in your response must come from a tool result.
"""


# ───────────────────────────── per-agent tools ────────────────────────────────


def _service_lookup_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        sid = str(args.get("service_id", "")).strip()
        if not sid:
            return {"error": "missing_service_id"}
        rec = get_service(sid)
        if rec is None:
            return {"error": "unknown_service", "service_id": sid}
        return {
            "service_id": rec.id,
            "customer_id": rec.customer_id,
            "service_class": rec.service_class,
            "commercial_tier": rec.commercial_tier,
            "bandwidth_gbps": rec.bandwidth_gbps,
            "endpoint_a_pop": rec.endpoint_a_pop,
            "endpoint_b_pop": rec.endpoint_b_pop,
            "n_hops": len(rec.service_path),
            "current_path_link_ids": list(rec.path_link_ids),
            "monthly_recurring_charge_eur": rec.monthly_recurring_charge_eur,
        }

    return Tool(
        name="service.lookup",
        description=(
            "Look up an existing customer service by id -- current path, "
            "bandwidth, class, tier, endpoints, monthly charge. Call this "
            "FIRST whenever the user names a specific service. If the "
            "user hasn't given you a service_id, ask them in your reply "
            "instead of guessing."
        ),
        parameters_schema={
            "type": "object",
            "properties": {"service_id": {"type": "string"}},
            "required": ["service_id"],
        },
        handler=handler,
        # NOT statically mandatory -- the hard safety gates that protect
        # against real damage (lock_manager + emit_intent_and_ticket) are
        # armed dynamically. Demanding service.lookup before the user has
        # even named a service forces a brittle abstain on natural
        # clarification flows.
    )


def _changes_enumerate_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        req = ChangeRequest(
            service_id=str(args["service_id"]),
            kind=str(args["kind"]),  # type: ignore[arg-type]
            target_bandwidth_gbps=args.get("target_bandwidth_gbps"),
            forbidden_carriers=frozenset(args.get("forbidden_carriers") or ()),
            operator=args.get("operator"),
        )
        return result_to_dict(enumerate_options(req))

    return Tool(
        name="changes.enumerate",
        description=(
            "Enumerate the ways to satisfy a planned change. kind in "
            "{bandwidth_upgrade, bandwidth_downgrade, path_swap, "
            "add_diversity, carrier_migration}. Returns numbered options."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "kind": {
                    "type": "string",
                    "enum": [
                        "bandwidth_upgrade", "bandwidth_downgrade",
                        "path_swap", "add_diversity", "carrier_migration",
                    ],
                },
                "target_bandwidth_gbps": {"type": ["number", "null"]},
                "forbidden_carriers": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "operator": {"type": ["string", "null"]},
            },
            "required": ["service_id", "kind"],
        },
        handler=handler,
    )


def _changes_detail_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        req = ChangeRequest(
            service_id=str(args["service_id"]),
            kind=str(args["kind"]),  # type: ignore[arg-type]
            target_bandwidth_gbps=args.get("target_bandwidth_gbps"),
            forbidden_carriers=frozenset(args.get("forbidden_carriers") or ()),
        )
        opt_id = str(args["option_id"])
        opt, full = detail_option(req, opt_id)
        if opt is None:
            return {
                "error": "option_not_found",
                "available_option_ids": [o.option_id for o in full.options],
            }
        return {
            "service_id": full.service_id,
            "selected_option": option_to_dict(opt),
            "service_context": {
                "current_bandwidth_gbps": full.current_bandwidth_gbps,
                "current_path_link_ids": list(full.current_path_link_ids),
            },
        }

    return Tool(
        name="changes.detail",
        description=(
            "Return the full plan for one option from a previous "
            "`changes.enumerate` call. Pass the option_id from that result."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "kind": {"type": "string"},
                "option_id": {"type": "string"},
                "target_bandwidth_gbps": {"type": ["number", "null"]},
                "forbidden_carriers": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["service_id", "kind", "option_id"],
        },
        handler=handler,
    )


def _next_window_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        link_ids = tuple(str(x) for x in args.get("link_ids", []))
        in_window = in_maintenance_window_now(links_to_touch=link_ids)
        suggestion = next_available_window(
            links_to_touch=link_ids,
            days_ahead=int(args.get("days_ahead", 14)),
        )
        return {
            "in_maintenance_window_now": in_window,
            "next_window": suggestion_to_dict(suggestion),
        }

    return Tool(
        name="maintenance.next_window",
        description=(
            "Returns the next non-conflicting maintenance window for the "
            "given set of link_ids + whether ANY of them is in an active "
            "window right now."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "link_ids": {"type": "array", "items": {"type": "string"}},
                "days_ahead": {"type": "integer", "default": 14},
            },
            "required": ["link_ids"],
        },
        handler=handler,
    )


def _lock_try_acquire_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        link_ids = frozenset(str(x) for x in args.get("link_ids", []))
        change_id = str(args["change_id"])
        outcome = lock_manager().try_acquire(
            change_id, link_ids, operator=args.get("operator"),
        )
        result: dict[str, Any] = {
            "granted": outcome.granted,
            "change_id": change_id,
            "conflict_with": (
                outcome.conflict_with.mitigation_id if outcome.conflict_with else None
            ),
            "conflict_links": (
                sorted(link_ids & outcome.conflict_with.locked_link_ids)
                if outcome.conflict_with
                else []
            ),
            "expires_at": (
                estimate_expiry().isoformat() if outcome.granted else None
            ),
            "reason": outcome.reason,
        }
        # Audit 3.3 — when we DO grant a lock, arm
        # `changes.emit_intent_and_ticket` as mandatory so the BaseAgent
        # refuses to final without either committing the change or
        # releasing the lock. Not-granted = no obligation.
        if outcome.granted:
            result["arms_mandatory"] = ["changes.emit_intent_and_ticket"]
        return result

    return Tool(
        name="lock_manager.try_acquire",
        description=(
            "Acquire mitigation/change locks on a set of link_ids. Returns "
            "granted=False if another in-flight change overlaps. REQUIRED "
            "before `changes.emit_intent_and_ticket`; the emit tool refuses "
            "to commit if no lock has been acquired."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "link_ids": {"type": "array", "items": {"type": "string"}},
                "operator": {"type": ["string", "null"]},
            },
            "required": ["change_id", "link_ids"],
        },
        handler=handler,
    )


def _emit_intent_and_ticket_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        service_id = str(args["service_id"])
        service = get_service(service_id)
        if service is None:
            return {"error": "unknown_service", "service_id": service_id}
        change_id = args.get("change_id")
        if not change_id:
            return {
                "error": "missing_change_id",
                "hint": (
                    "pass the change_id you used with lock_manager.try_acquire "
                    "so emit can verify the lock is still held"
                ),
            }
        req = ChangeRequest(
            service_id=service_id,
            kind=str(args["kind"]),  # type: ignore[arg-type]
            target_bandwidth_gbps=args.get("target_bandwidth_gbps"),
            forbidden_carriers=frozenset(args.get("forbidden_carriers") or ()),
            operator=args.get("operator"),
        )
        opt, _ = detail_option(req, str(args["option_id"]))
        if opt is None:
            return {"error": "option_not_found"}
        if not opt.feasible:
            return {
                "error": "option_not_feasible",
                "binding_constraints": list(opt.binding_constraints),
            }
        # Verify the lock is actually held — without this check the operator
        # could skip lock_manager.try_acquire and step on a parallel change.
        touched = frozenset(opt.new_path_link_ids) | frozenset(opt.backup_path_link_ids)
        if not lock_manager().covers(str(change_id), touched):
            holder = lock_manager().holder_for(str(change_id))
            return {
                "error": "lock_not_held",
                "change_id": change_id,
                "missing_links": (
                    sorted(touched - holder.locked_link_ids) if holder
                    else sorted(touched)
                ),
                "hint": (
                    "call lock_manager.try_acquire with this change_id and "
                    "all of new_path_link_ids + backup_path_link_ids first"
                ),
            }
        # Audit 3.2 — wrap the build / ticket-creation work in try/finally
        # so any exception releases the lock the operator just acquired.
        # Without this, a build_intent / next_available_window / ticket-
        # create crash leaves the lock held for the full 10-min TTL and
        # blocks every parallel post-sales change on the same link set.
        emit_succeeded = False
        try:
            intent = build_intent(service, opt)
            rollback = build_rollback(service, opt)
            # SNOW change ticket — schedule against next maintenance window if needed.
            window_start: datetime | None = None
            window_end: datetime | None = None
            if opt.requires_maintenance_window:
                suggestion = next_available_window(
                    links_to_touch=opt.new_path_link_ids,
                    days_ahead=int(args.get("days_ahead", 14)),
                )
                if suggestion is not None:
                    window_start = suggestion.starts_at
                    window_end = suggestion.ends_at
                else:
                    # No window within the lookahead — default to a 24h
                    # horizon. Store as tz-aware UTC to match the rest of
                    # the ticket; the maintenance store's slots are naive
                    # so we strip tz only when handing back to maintenance
                    # code.
                    window_start = datetime.now(UTC) + timedelta(hours=24)
                    window_end = window_start + timedelta(hours=2)
            ticket = change_ticket_store().create(
                service_id=service.id,
                customer_id=service.customer_id,
                operator=args.get("operator"),
                summary=opt.summary,
                option_id=opt.option_id,
                affected_link_ids=opt.new_path_link_ids,
                requires_two_person_approval=opt.requires_two_person_approval,
                requested_window_start=window_start,
                requested_window_end=window_end,
                tenant_id=service.tenant_id,
            )
            emit_succeeded = True
        finally:
            if not emit_succeeded:
                # Hand the lock back so a retry / different change can
                # touch the same links without waiting for the TTL.
                lock_manager().release(str(change_id))
        return {
            "change_id": ticket.change_id,
            "lock_change_id": str(change_id),
            "service_id": service.id,
            "customer_id": service.customer_id,
            "tenant_id": service.tenant_id,
            "intent_id": intent["intent_id"],
            "rollback_intent_id": rollback["intent_id"],
            "intent": intent,
            "rollback_intent": rollback,
            "change_ticket": {
                "change_id": ticket.change_id,
                "state": ticket.state,
                "summary": ticket.summary,
                "requires_two_person_approval": ticket.requires_two_person_approval,
                "tenant_id": ticket.tenant_id,
                "requested_window_start": (
                    ticket.requested_window_start.isoformat()
                    if ticket.requested_window_start else None
                ),
                "requested_window_end": (
                    ticket.requested_window_end.isoformat()
                    if ticket.requested_window_end else None
                ),
            },
        }

    return Tool(
        name="changes.emit_intent_and_ticket",
        description=(
            "Commit the operator's choice. Builds intent JSON + rollback intent "
            "(for Phase 4 NAPI-Write) and creates a SNOW change ticket. REFUSES "
            "to commit if no lock is held under the supplied change_id on the "
            "option's links — call lock_manager.try_acquire first. If the "
            "option requires a maintenance window, the ticket is scheduled "
            "against the next available slot via `maintenance.next_window`. "
            "MANDATORY on Turn 3: once a lock is acquired, the agent must "
            "call this so the lock is either consumed by a real change or "
            "released — otherwise the lock leaks until the 10-min TTL."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "kind": {"type": "string"},
                "option_id": {"type": "string"},
                "change_id": {"type": "string"},
                "target_bandwidth_gbps": {"type": ["number", "null"]},
                "forbidden_carriers": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "operator": {"type": ["string", "null"]},
                "days_ahead": {"type": "integer", "default": 14},
            },
            "required": ["service_id", "kind", "option_id", "change_id"],
        },
        handler=handler,
        # Audit 3.3 — NOT statically mandatory (Turn-1 enumerate / Turn-2
        # detail flows shouldn't have to call emit). Instead, the
        # `lock_manager.try_acquire` handler arms this tool dynamically
        # (via BaseAgent's `arms_mandatory` mechanism) ONLY when a lock
        # was actually granted. Semantics: if you hold a lock, you must
        # either commit it to a real change or release it.
    )


def _change_ticket_approve_tool() -> Tool:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        change_id = str(args["change_id"])
        approver = str(args["approver"])
        store = change_ticket_store()
        ticket = store.approve(change_id, approver)
        if ticket is None:
            return {"error": "unknown_change_id", "change_id": change_id}
        return {
            "change_id": change_id,
            "approvers": list(ticket.approvers),
            "fully_approved": store.fully_approved(change_id),
        }

    return Tool(
        name="change_ticket.approve",
        description=(
            "Record an approver on a change ticket. Two-person changes require "
            "two distinct approvers before NAPI-Write will push."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "approver": {"type": "string"},
            },
            "required": ["change_id", "approver"],
        },
        handler=handler,
    )


def build_agent(llm: LLMClient) -> BaseAgent:
    tools = ToolRegistry()
    tools.register(_service_lookup_tool())             # mandatory
    tools.register(twin_customer_lookup_tool())
    tools.register(_changes_enumerate_tool())
    tools.register(_changes_detail_tool())
    tools.register(solver_paths_tool())
    tools.register(solver_diverse_pairs_tool())
    tools.register(_next_window_tool())
    tools.register(_lock_try_acquire_tool())            # mandatory at execute time
    tools.register(_emit_intent_and_ticket_tool())
    tools.register(_change_ticket_approve_tool())
    return BaseAgent(
        name="postsales",
        system_prompt=SYSTEM_PROMPT,
        llm=llm,
        tools=tools,
        tool_cap=12,
        abstain_floor=2,
    )
